import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import {
	ApiError,
	getCodeSession,
	getSessionCoverage,
	getSettings,
	listTerminalAgents,
	reconcileCodeSession,
	restoreCodeSession,
	type ReconciledLayout
} from '#lib/api/client.js';
import CodePageHost from './fixtures/code-page-host.svelte';
import { forgetCodeSession } from './live-terminals.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof import('#lib/api/client.js')>()),
	getCodeSession: vi.fn(),
	getSessionCoverage: vi.fn(),
	getSettings: vi.fn(),
	listTerminalAgents: vi.fn(),
	reconcileCodeSession: vi.fn(),
	restoreCodeSession: vi.fn()
}));
vi.mock('./terminal-pane.svelte', () => import('./fixtures/terminal-pane-stub.svelte'));

type SentLayout = { tabs: { panes: { id: string }[] }[] };
const savedLayout = {
	tabs: [{ id: 'tab-1', direction: null, ratio: 0.5, panes: [{ id: 'pane-1', kind: 'shell' }] }],
	activeTabId: 'tab-1'
};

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

const sentLayout = (call: number) =>
	vi.mocked(reconcileCodeSession).mock.calls[call]![1] as SentLayout;
const paneCount = (layout: SentLayout) =>
	layout.tabs.reduce((sum, tab) => sum + tab.panes.length, 0);

function holdReconciles() {
	const releases: (() => void)[] = [];
	vi.mocked(reconcileCodeSession).mockImplementation(
		(_id, layout) => new Promise((resolve) => releases.push(() => resolve(answerAll(layout))))
	);
	return releases;
}

const coverage = {
	total_messages: 4,
	covered_count: 0,
	uncovered_count: 4,
	uncovered_tokens: 1000,
	covered_tokens: 0,
	last_folded_at: null,
	running: false,
	failure_reason: null
};

beforeEach(() => {
	vi.mocked(getSessionCoverage).mockReset().mockResolvedValue(coverage);
	vi.mocked(getSettings)
		.mockReset()
		.mockResolvedValue({
			graph: { enabled: true, rendering: true, extraction_chunk_tokens: 4000 }
		} as never);
	vi.mocked(getCodeSession)
		.mockReset()
		.mockResolvedValue({ id: 's1', folder: '/p', layout: savedLayout } as never);
	vi.mocked(listTerminalAgents)
		.mockReset()
		.mockResolvedValue([{ kind: 'shell', label: 'Shell' }]);
	vi.mocked(restoreCodeSession)
		.mockReset()
		.mockImplementation(async () => answerAll(savedLayout));
	vi.mocked(reconcileCodeSession)
		.mockReset()
		.mockImplementation(async (_id, layout) => answerAll(layout));
});

afterEach(() => forgetCodeSession('s1'));

async function readyPage() {
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	vi.mocked(restoreCodeSession).mockClear();
	vi.mocked(reconcileCodeSession).mockClear();
	return screen;
}

test('opening_a_session_restores_it_on_the_server_and_never_writes_the_layout_back', async () => {
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	expect(restoreCodeSession).toHaveBeenCalledTimes(1);
	expect(reconcileCodeSession).not.toHaveBeenCalled();
});

test('a_session_without_a_saved_layout_starts_one_shell_tab', async () => {
	vi.mocked(getCodeSession).mockResolvedValue({ id: 's1', folder: '/p', layout: null } as never);
	vi.mocked(restoreCodeSession).mockResolvedValue({ layout: null, panes: [] });
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', expect.stringMatching(/^t-/));
	expect(reconcileCodeSession).toHaveBeenCalledTimes(1);
	expect(paneCount(sentLayout(0))).toBe(1);
});

test('a_new_tab_is_sent_in_the_layout_and_its_pane_gets_the_returned_terminal', async () => {
	const screen = await readyPage();
	await screen.getByTestId('code-add-tab').click();
	await screen.getByTestId('code-add-agent-shell').click();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	expect(paneCount(sentLayout(0))).toBe(2);
	await expect.element(screen.getByTestId('code-tab').nth(1)).toBeVisible();
});

test('a_closed_tab_leaves_at_once_and_the_reduced_layout_is_sent', async () => {
	const screen = await readyPage();
	const releases = holdReconciles();
	await screen.getByTestId('code-tab-close').click();
	await expect.element(screen.getByTestId('code-empty')).toBeVisible();
	expect(paneCount(sentLayout(0))).toBe(0);
	releases[0]!();
});

test('a_tab_closed_while_the_session_is_left_and_reopened_does_not_come_back', async () => {
	const first = await readyPage();
	const releases = holdReconciles();
	await first.getByTestId('code-tab-close').click();
	await first.unmount();
	const second = await render(CodePageHost);
	await expect.element(second.getByTestId('code-empty')).toBeVisible();
	releases[0]!();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	await expect.element(second.getByTestId('code-empty')).toBeVisible();
	expect(reconcileCodeSession).toHaveBeenCalledTimes(1);
	expect(restoreCodeSession).not.toHaveBeenCalled();
});

test('a_remount_during_a_request_shows_the_terminal_the_request_returns', async () => {
	const first = await readyPage();
	const releases = holdReconciles();
	await first.getByTestId('code-split-right').click();
	await first.getByTestId('code-split-right-agent-shell').click();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	await first.unmount();
	const second = await render(CodePageHost);
	await expect
		.element(second.getByTestId('stub-pane').nth(1))
		.toHaveAttribute('data-terminal-id', '');
	releases[0]!();
	await expect
		.element(second.getByTestId('stub-pane').nth(1))
		.toHaveAttribute('data-terminal-id', expect.stringMatching(/^t-/));
	expect(reconcileCodeSession).toHaveBeenCalledTimes(1);
});

test('edits_made_during_a_request_are_sent_together_as_the_newest_layout_afterwards', async () => {
	const screen = await readyPage();
	const releases = holdReconciles();
	await screen.getByTestId('code-split-right').click();
	await screen.getByTestId('code-split-right-agent-shell').click();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	await screen.getByTestId('code-add-tab').click();
	await screen.getByTestId('code-add-agent-shell').click();
	expect(reconcileCodeSession).toHaveBeenCalledTimes(1);
	releases[0]!();
	await vi.waitFor(() => expect(releases).toHaveLength(2));
	releases[1]!();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(2));
	expect(paneCount(sentLayout(0))).toBe(2);
	expect(paneCount(sentLayout(1))).toBe(3);
});

test('a_failed_request_shows_an_error_and_retry_sends_the_latest_layout', async () => {
	const screen = await readyPage();
	vi.mocked(reconcileCodeSession).mockRejectedValueOnce(new Error('split offline'));
	await screen.getByTestId('code-split-right').click();
	await screen.getByTestId('code-split-right-agent-shell').click();
	await expect.element(screen.getByText('split offline')).toBeVisible();
	await screen.getByTestId('code-add-tab').click();
	await screen.getByTestId('code-add-agent-shell').click();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(2));
	await expect.element(screen.getByText('split offline')).not.toBeInTheDocument();
	expect(paneCount(sentLayout(1))).toBe(3);

	vi.mocked(reconcileCodeSession).mockRejectedValueOnce(new Error('still offline'));
	await screen.getByTestId('code-tab-close').first().click();
	await expect.element(screen.getByText('still offline')).toBeVisible();
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect.element(screen.getByText('still offline')).not.toBeInTheDocument();
	expect(reconcileCodeSession).toHaveBeenCalledTimes(4);
	expect(paneCount(sentLayout(3))).toBe(1);
});

test('a_pane_that_could_not_start_shows_its_error_with_a_retry', async () => {
	const screen = await readyPage();
	vi.mocked(reconcileCodeSession).mockImplementationOnce(async (_id, layout) => ({
		layout,
		panes: [
			{ pane_id: 'pane-1', terminal_id: null, exited: false, error: 'claude is not installed' }
		]
	}));
	await screen.getByTestId('code-split-right').click();
	await screen.getByTestId('code-split-right-agent-shell').click();
	await expect.element(screen.getByText('claude is not installed')).toBeVisible();
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect.element(screen.getByText('claude is not installed')).not.toBeInTheDocument();
});

test('a_failed_restore_keeps_the_controls_disabled_and_retry_runs_it_again', async () => {
	vi.mocked(getCodeSession).mockRejectedValueOnce(new Error('offline'));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByText('offline')).toBeVisible();
	await expect.element(screen.getByTestId('code-add-tab')).toBeDisabled();
	await expect.element(screen.getByTestId('code-split-right')).toBeDisabled();
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	await expect.element(screen.getByTestId('code-add-tab')).toBeEnabled();
});

test('a_failed_startup_restore_is_sent_again_by_retry', async () => {
	vi.mocked(restoreCodeSession).mockRejectedValueOnce(new Error('restore offline'));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByText('restore offline')).toBeVisible();
	await expect.element(screen.getByTestId('code-add-tab')).toBeDisabled();
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	expect(restoreCodeSession).toHaveBeenCalledTimes(2);
	expect(reconcileCodeSession).not.toHaveBeenCalled();
});

test('a_session_with_no_terminals_on_this_machine_says_to_open_it_on_the_laptop', async () => {
	vi.mocked(getCodeSession).mockRejectedValue(
		new ApiError(409, 'code_session_not_local', 'Runs on another device')
	);
	const screen = await render(CodePageHost);
	await expect.element(screen.getByTestId('code-open-on-laptop')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
	expect(restoreCodeSession).not.toHaveBeenCalled();
});

test('a_plain_404_is_a_missing_session_with_the_normal_error_and_retry', async () => {
	vi.mocked(getCodeSession).mockRejectedValue(new ApiError(404, undefined, 'Not found'));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByText('Not found')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Retry' })).toBeVisible();
	await expect.element(screen.getByTestId('code-open-on-laptop')).not.toBeInTheDocument();
});

test('the_add_tab_button_is_disabled_at_the_tab_limit', async () => {
	const full = {
		tabs: Array.from({ length: 16 }, (_, n) => ({
			id: `tab-${n}`,
			direction: null,
			ratio: 0.5,
			panes: [{ id: `pane-${n}`, kind: 'shell' }]
		})),
		activeTabId: 'tab-0'
	};
	vi.mocked(getCodeSession).mockResolvedValue({ id: 's1', folder: '/p', layout: full } as never);
	vi.mocked(restoreCodeSession).mockImplementation(async () => answerAll(full));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByTestId('code-add-tab')).toBeDisabled();
	await expect
		.element(screen.getByTestId('code-add-tab'))
		.toHaveAttribute('title', 'At most 16 tabs');
});

test('a_clean_exit_closes_the_pane_like_its_close_button_and_saves_the_layout', async () => {
	const screen = await readyPage();
	await screen.getByRole('button', { name: 'Exit pane pane-1 cleanly' }).click();
	await expect.element(screen.getByTestId('code-empty')).toBeVisible();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	expect(paneCount(sentLayout(0))).toBe(0);
});

test('a_clean_exit_in_a_split_collapses_it_and_leaves_the_other_pane', async () => {
	const screen = await readyPage();
	await screen.getByTestId('code-split-right').click();
	await screen.getByTestId('code-split-right-agent-shell').click();
	await expect.element(screen.getByTestId('stub-pane').nth(1)).toBeVisible();
	vi.mocked(reconcileCodeSession).mockClear();
	await screen.getByRole('button', { name: 'Exit pane pane-1 cleanly' }).click();
	await vi.waitFor(() => expect(screen.getByTestId('stub-pane').elements()).toHaveLength(1));
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	expect(paneCount(sentLayout(0))).toBe(1);
});

test('a_non_zero_exit_keeps_the_pane_marked_exited_and_saves_nothing', async () => {
	const screen = await readyPage();
	await screen.getByRole('button', { name: 'Exit pane pane-1 with 3' }).click();
	await expect.element(screen.getByTestId('stub-pane')).toHaveAttribute('data-exited', '3');
	expect(reconcileCodeSession).not.toHaveBeenCalled();
});

test('the_top_bar_shows_the_coverage_ring_and_rereads_coverage_when_a_turn_settles', async () => {
	const screen = await readyPage();
	const ring = screen.getByTestId('coverage-ring');
	await expect.element(ring).toHaveAttribute('data-fill', '0.25');

	vi.mocked(getSessionCoverage).mockResolvedValue({
		...coverage,
		uncovered_tokens: 3000,
		uncovered_count: 6
	});
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed', { detail: 'other-session' }));
	window.dispatchEvent(new CustomEvent('verstehen:sessions-changed', { detail: 's1' }));
	await expect.element(ring).toHaveAttribute('data-fill', '0.75');
	expect(getSessionCoverage).toHaveBeenLastCalledWith('s1');
});

test('coverage_rereads_keep_one_request_in_flight_and_one_follow_up_with_the_newest_answer_last', async () => {
	const screen = await readyPage();
	const ring = screen.getByTestId('coverage-ring');
	await expect.element(ring).toHaveAttribute('data-fill', '0.25');
	vi.mocked(getSessionCoverage).mockClear();
	const answers: ((value: typeof coverage) => void)[] = [];
	vi.mocked(getSessionCoverage).mockImplementation(
		() => new Promise((resolve) => answers.push(resolve))
	);

	window.dispatchEvent(new CustomEvent('verstehen:extractions-changed'));
	await vi.waitFor(() => expect(answers).toHaveLength(1));
	for (let i = 0; i < 5; i++)
		window.dispatchEvent(new CustomEvent('verstehen:extractions-changed'));
	await new Promise((resolve) => setTimeout(resolve, 400));
	expect(getSessionCoverage).toHaveBeenCalledTimes(1);

	answers[0]!({ ...coverage, uncovered_tokens: 2000, uncovered_count: 3 });
	await vi.waitFor(() => expect(answers).toHaveLength(2));
	answers[1]!({ ...coverage, uncovered_tokens: 3000, uncovered_count: 6 });
	await expect.element(ring).toHaveAttribute('data-fill', '0.75');
	await new Promise((resolve) => setTimeout(resolve, 400));
	expect(getSessionCoverage).toHaveBeenCalledTimes(2);
});

test('split_buttons_offer_shell_and_installed_agents_and_split_with_the_picked_kind', async () => {
	vi.mocked(listTerminalAgents).mockResolvedValue([
		{ kind: 'shell', label: 'Shell' },
		{ kind: 'claude', label: 'Claude Code' }
	]);
	const screen = await readyPage();
	await screen.getByTestId('code-split-down').click();
	await expect.element(screen.getByTestId('code-split-down-agent-shell')).toBeVisible();
	await screen.getByTestId('code-split-down-agent-claude').click();
	await vi.waitFor(() => expect(reconcileCodeSession).toHaveBeenCalledTimes(1));
	const panes = (sentLayout(0) as unknown as { tabs: { panes: { kind: string }[] }[] }).tabs[0]!
		.panes;
	expect(panes.map((pane) => pane.kind)).toEqual(['shell', 'claude']);
	await expect.element(screen.getByTestId('code-split-down-agent-claude')).not.toBeInTheDocument();
});
