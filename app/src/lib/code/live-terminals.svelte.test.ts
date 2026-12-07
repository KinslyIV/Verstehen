import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { reconcileCodeSession, type ReconciledLayout } from '#lib/api/client.js';
import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import type { LiveXterm } from './live-xterm.svelte.js';
import { closePane, createTab, dismissPaneNotice, emptyLayout, splitPane } from './layout.js';
import {
	editLayout,
	forgetCodeSession,
	getLiveCodeSession,
	getLiveXterm,
	IDLE_XTERM_TIMEOUT_MS,
	mountCodeSession,
	startLiveCodeSession,
	syncLayout
} from './live-terminals.svelte.js';

vi.mock('#lib/api/client.js', () => ({ reconcileCodeSession: vi.fn() }));
vi.mock('#lib/layout/idle-cleanup.js', () => ({ scheduleCleanup: vi.fn() }));

type SentLayout = { tabs: { panes: { id: string }[] }[] };
const sentPaneIds = (call: number) =>
	(vi.mocked(reconcileCodeSession).mock.calls[call]![1] as SentLayout).tabs.flatMap((tab) =>
		tab.panes.map((pane) => pane.id)
	);

function answerAll(layout: unknown): ReconciledLayout {
	const sent = layout as SentLayout;
	return {
		layout: sent,
		panes: sent.tabs.flatMap((tab) =>
			tab.panes.map((pane) => ({
				pane_id: pane.id,
				terminal_id: `t-${pane.id}`,
				exited: false,
				error: null
			}))
		)
	};
}

function deferredReconciles() {
	const releases: (() => void)[] = [];
	vi.mocked(reconcileCodeSession).mockImplementation(
		(_id, layout) => new Promise((resolve) => releases.push(() => resolve(answerAll(layout))))
	);
	return releases;
}

const terminalIds = () =>
	getLiveCodeSession('s1')!.layout.tabs.flatMap((tab) => tab.panes.map((pane) => pane.terminalId));

beforeEach(() => {
	vi.mocked(scheduleCleanup).mockReset();
	vi.mocked(reconcileCodeSession)
		.mockReset()
		.mockImplementation(async (_id, layout) => answerAll(layout));
});
afterEach(() => {
	for (const id of ['s1', 's2', 's3', 's4', 's5', 's6']) forgetCodeSession(id);
	vi.useRealTimers();
});

const paneNotices = () =>
	getLiveCodeSession('s1')!.layout.tabs.flatMap((tab) => tab.panes.map((pane) => pane.notice));

test('a_notice_in_the_answer_shows_on_its_pane_and_stays_dismissed_when_the_terminal_is_unchanged', async () => {
	vi.mocked(reconcileCodeSession).mockImplementation(async (_id, layout) => {
		const answer = answerAll(layout);
		return {
			...answer,
			panes: answer.panes.map((pane) => ({ ...pane, notice: 'Previous conversation not found' }))
		};
	});
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'claude'));
	await syncLayout('s1');
	expect(paneNotices()).toEqual(['Previous conversation not found']);
	const paneId = getLiveCodeSession('s1')!.layout.tabs[0]!.panes[0]!.id;
	editLayout('s1', (layout) => dismissPaneNotice(layout, paneId));
	expect(paneNotices()).toEqual([null]);
	await syncLayout('s1');
	expect(paneNotices()).toEqual([null]);
});

test('the_answer_gives_each_pane_its_terminal_id', async () => {
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	await syncLayout('s1');
	expect(terminalIds()).toEqual([expect.stringMatching(/^t-/)]);
	expect(getLiveCodeSession('s1')!.error).toBeNull();
});

test('edits_during_a_request_are_sent_once_after_it_and_only_the_newest_layout_is_sent', async () => {
	const releases = deferredReconciles();
	const one = createTab(emptyLayout(), 'shell');
	startLiveCodeSession('s1', '/p', one);
	const first = syncLayout('s1');
	editLayout('s1', (layout) => splitPane(layout, layout.tabs[0]!.id, 'right'));
	void syncLayout('s1');
	editLayout('s1', (layout) => createTab(layout, 'shell'));
	const last = syncLayout('s1');
	expect(reconcileCodeSession).toHaveBeenCalledTimes(1);
	releases[0]!();
	await vi.waitFor(() => expect(releases).toHaveLength(2));
	releases[1]!();
	await Promise.all([first, last]);
	expect(reconcileCodeSession).toHaveBeenCalledTimes(2);
	expect(sentPaneIds(0)).toHaveLength(1);
	expect(sentPaneIds(1)).toHaveLength(3);
	expect(terminalIds()).toEqual([
		expect.stringMatching(/^t-/),
		expect.stringMatching(/^t-/),
		expect.stringMatching(/^t-/)
	]);
});

test('a_pane_removed_during_a_request_gets_no_terminal_and_the_next_request_omits_it', async () => {
	const releases = deferredReconciles();
	const base = createTab(emptyLayout(), 'shell');
	const split = splitPane(base, base.tabs[0]!.id, 'right');
	const [kept, removed] = split.tabs[0]!.panes;
	startLiveCodeSession('s1', '/p', split);
	const pending = syncLayout('s1');
	editLayout('s1', (current) => closePane(current, current.tabs[0]!.id, removed!.id));
	void syncLayout('s1');
	releases[0]!();
	await vi.waitFor(() => expect(releases).toHaveLength(2));
	releases[1]!();
	await pending;
	expect(sentPaneIds(1)).toEqual([kept!.id]);
	expect(terminalIds()).toEqual([`t-${kept!.id}`]);
});

test('a_failed_request_sets_the_error_and_a_retry_sends_the_newest_layout', async () => {
	const base = createTab(emptyLayout(), 'shell');
	startLiveCodeSession('s1', '/p', base);
	vi.mocked(reconcileCodeSession).mockRejectedValueOnce(new Error('offline'));
	await syncLayout('s1');
	expect(getLiveCodeSession('s1')!.error).toBe('offline');
	expect(terminalIds()).toEqual([null]);
	editLayout('s1', (layout) => createTab(layout, 'shell'));
	await syncLayout('s1');
	expect(sentPaneIds(1)).toHaveLength(2);
	expect(getLiveCodeSession('s1')!.error).toBeNull();
	expect(terminalIds()).toEqual([expect.stringMatching(/^t-/), expect.stringMatching(/^t-/)]);
});

test('an_error_on_one_pane_is_kept_while_the_other_panes_get_their_terminals', async () => {
	const tab = createTab(emptyLayout(), 'claude');
	const layout = splitPane(tab, tab.tabs[0]!.id, 'right', 'shell');
	const [agent, shell] = layout.tabs[0]!.panes;
	startLiveCodeSession('s1', '/p', layout);
	vi.mocked(reconcileCodeSession).mockResolvedValueOnce({
		layout: {},
		panes: [
			{ pane_id: agent!.id, terminal_id: null, exited: false, error: 'claude is not installed' },
			{ pane_id: shell!.id, terminal_id: 't-shell', exited: false, error: null }
		]
	});
	await syncLayout('s1');
	expect(getLiveCodeSession('s1')!.error).toBe('claude is not installed');
	expect(terminalIds()).toEqual([null, 't-shell']);
});

test('exited_panes_from_the_answer_are_marked', async () => {
	const base = createTab(emptyLayout(), 'shell');
	startLiveCodeSession('s1', '/p', base);
	const paneId = base.tabs[0]!.panes[0]!.id;
	vi.mocked(reconcileCodeSession).mockResolvedValueOnce({
		layout: {},
		panes: [{ pane_id: paneId, terminal_id: 't-old', exited: true, error: null }]
	});
	await syncLayout('s1');
	expect(getLiveCodeSession('s1')!.layout.tabs[0]!.panes[0]).toMatchObject({
		terminalId: 't-old',
		exited: true
	});
});

test('a_failed_request_with_an_edit_queued_still_sends_the_newest_layout_once_and_shows_no_error_when_it_works', async () => {
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	const rejections: ((error: Error) => void)[] = [];
	vi.mocked(reconcileCodeSession).mockImplementationOnce(
		() => new Promise((_resolve, reject) => rejections.push(reject))
	);
	const first = syncLayout('s1');
	editLayout('s1', (layout) => createTab(layout, 'shell'));
	void syncLayout('s1');
	rejections[0]!(new Error('offline'));
	await first;
	expect(reconcileCodeSession).toHaveBeenCalledTimes(2);
	expect(sentPaneIds(1)).toHaveLength(2);
	expect(getLiveCodeSession('s1')!.error).toBeNull();
	expect(terminalIds()).toEqual([expect.stringMatching(/^t-/), expect.stringMatching(/^t-/)]);
});

test('a_failed_request_with_an_edit_queued_shows_retry_only_when_the_newest_send_fails_too', async () => {
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	const rejections: ((error: Error) => void)[] = [];
	vi.mocked(reconcileCodeSession)
		.mockImplementationOnce(() => new Promise((_resolve, reject) => rejections.push(reject)))
		.mockRejectedValueOnce(new Error('still offline'));
	const first = syncLayout('s1');
	editLayout('s1', (layout) => createTab(layout, 'shell'));
	void syncLayout('s1');
	rejections[0]!(new Error('offline'));
	await first;
	expect(reconcileCodeSession).toHaveBeenCalledTimes(2);
	expect(getLiveCodeSession('s1')!.error).toBe('still offline');
	await syncLayout('s1');
	expect(reconcileCodeSession).toHaveBeenCalledTimes(3);
	expect(sentPaneIds(2)).toHaveLength(2);
	expect(getLiveCodeSession('s1')!.error).toBeNull();
});

test('a_failure_without_a_queued_edit_shows_the_error_and_leaves_no_request_in_flight', async () => {
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	vi.mocked(reconcileCodeSession).mockRejectedValueOnce(new Error('offline'));
	await syncLayout('s1');
	expect(reconcileCodeSession).toHaveBeenCalledTimes(1);
	expect(getLiveCodeSession('s1')!.error).toBe('offline');
	await syncLayout('s1');
	expect(reconcileCodeSession).toHaveBeenCalledTimes(2);
	expect(getLiveCodeSession('s1')!.error).toBeNull();
});

test('forgetting_the_session_during_a_request_leaves_no_request_in_flight', async () => {
	const releases = deferredReconciles();
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	const pending = syncLayout('s1');
	forgetCodeSession('s1');
	void syncLayout('s1');
	releases[0]!();
	await pending;
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	const next = syncLayout('s1');
	await vi.waitFor(() => expect(releases).toHaveLength(2));
	releases[1]!();
	await next;
	expect(reconcileCodeSession).toHaveBeenCalledTimes(2);
});

test('a_pane_whose_shell_exited_cleanly_while_away_is_closed_and_the_shorter_layout_is_sent', async () => {
	const base = createTab(createTab(emptyLayout(), 'shell'), 'shell');
	startLiveCodeSession('s1', '/p', base);
	const [away, other] = base.tabs.map((tab) => tab.panes[0]!.id);
	vi.mocked(reconcileCodeSession).mockResolvedValueOnce({
		layout: {},
		panes: [
			{ pane_id: away!, terminal_id: 't-away', exited: true, exit_code: 0, error: null },
			{ pane_id: other!, terminal_id: 't-other', exited: true, exit_code: 3, error: null }
		]
	});
	await syncLayout('s1');
	const panes = getLiveCodeSession('s1')!.layout.tabs.flatMap((tab) => tab.panes);
	expect(panes.map((pane) => pane.id)).toEqual([other]);
	expect(reconcileCodeSession).toHaveBeenCalledTimes(2);
	expect(sentPaneIds(1)).toEqual([other]);
});

test('disposing_a_closed_pane_schedules_idle_cleanup', async () => {
	const dispose = vi.fn();
	const StubXterm = vi.fn(function () {
		return { dispose };
	}) as unknown as typeof LiveXterm;
	const base = createTab(emptyLayout(), 'shell');
	const split = splitPane(base, base.tabs[0]!.id, 'right');
	startLiveCodeSession('s1', '/p', split);
	await syncLayout('s1');
	const [kept, closed] = getLiveCodeSession('s1')!.layout.tabs[0]!.panes;
	getLiveXterm('s1', kept!.terminalId!, StubXterm);
	getLiveXterm('s1', closed!.terminalId!, StubXterm);

	editLayout('s1', (layout) => closePane(layout, layout.tabs[0]!.id, closed!.id));
	expect(dispose).toHaveBeenCalledTimes(1);
	expect(scheduleCleanup).toHaveBeenCalledTimes(1);
});

test('evicting_an_unmounted_session_schedules_idle_cleanup', () => {
	const dispose = vi.fn();
	const StubXterm = vi.fn(function () {
		return { dispose };
	}) as unknown as typeof LiveXterm;
	getLiveXterm('s1', 't-1', StubXterm);
	for (const id of ['s1', 's2']) {
		const unmount = mountCodeSession(id);
		unmount();
	}
	expect(dispose).not.toHaveBeenCalled();
	expect(scheduleCleanup).not.toHaveBeenCalled();

	const unmountThird = mountCodeSession('s3');
	unmountThird();
	expect(dispose).toHaveBeenCalledTimes(1);
	expect(scheduleCleanup).toHaveBeenCalledTimes(1);
});

test('an_unmounted_session_disposes_its_xterms_after_the_idle_timeout_and_keeps_its_layout', () => {
	vi.useFakeTimers();
	const dispose = vi.fn();
	const StubXterm = vi.fn(function () {
		return { dispose };
	}) as unknown as typeof LiveXterm;
	startLiveCodeSession('s1', '/p', createTab(emptyLayout(), 'shell'));
	const unmount = mountCodeSession('s1');
	getLiveXterm('s1', 't-1', StubXterm);
	unmount();

	vi.advanceTimersByTime(IDLE_XTERM_TIMEOUT_MS - 1);
	expect(dispose).not.toHaveBeenCalled();
	expect(scheduleCleanup).not.toHaveBeenCalled();

	vi.advanceTimersByTime(1);
	expect(dispose).toHaveBeenCalledTimes(1);
	expect(scheduleCleanup).toHaveBeenCalledTimes(1);
	expect(getLiveCodeSession('s1')).toBeDefined();
});

test('remounting_before_the_idle_timeout_cancels_idle_eviction', () => {
	vi.useFakeTimers();
	const dispose = vi.fn();
	const StubXterm = vi.fn(function () {
		return { dispose };
	}) as unknown as typeof LiveXterm;
	const unmountFirst = mountCodeSession('s1');
	getLiveXterm('s1', 't-1', StubXterm);
	unmountFirst();

	vi.advanceTimersByTime(IDLE_XTERM_TIMEOUT_MS / 2);
	const unmountSecond = mountCodeSession('s1');
	vi.advanceTimersByTime(IDLE_XTERM_TIMEOUT_MS * 2);
	expect(dispose).not.toHaveBeenCalled();

	unmountSecond();
	vi.advanceTimersByTime(IDLE_XTERM_TIMEOUT_MS - 1);
	expect(dispose).not.toHaveBeenCalled();
	vi.advanceTimersByTime(1);
	expect(dispose).toHaveBeenCalledTimes(1);
});

test('forgetting_a_hidden_session_cancels_its_idle_timer', () => {
	vi.useFakeTimers();
	const dispose = vi.fn();
	const StubXterm = vi.fn(function () {
		return { dispose };
	}) as unknown as typeof LiveXterm;
	const unmount = mountCodeSession('s1');
	getLiveXterm('s1', 't-1', StubXterm);
	unmount();

	forgetCodeSession('s1');
	expect(dispose).toHaveBeenCalledTimes(1);
	expect(scheduleCleanup).toHaveBeenCalledTimes(1);

	getLiveXterm('s1', 't-2', StubXterm);
	vi.advanceTimersByTime(IDLE_XTERM_TIMEOUT_MS);
	expect(dispose).toHaveBeenCalledTimes(1);
});

test('lru_eviction_cancels_the_evicted_sessions_idle_timer', () => {
	vi.useFakeTimers();
	const dispose = vi.fn();
	const StubXterm = vi.fn(function () {
		return { dispose };
	}) as unknown as typeof LiveXterm;
	getLiveXterm('s1', 't-1', StubXterm);
	mountCodeSession('s1')();
	mountCodeSession('s2')();
	const unmountThird = mountCodeSession('s3');
	expect(dispose).toHaveBeenCalledTimes(1);

	getLiveXterm('s1', 't-2', StubXterm);
	vi.advanceTimersByTime(IDLE_XTERM_TIMEOUT_MS);
	expect(dispose).toHaveBeenCalledTimes(1);
	unmountThird();
});
