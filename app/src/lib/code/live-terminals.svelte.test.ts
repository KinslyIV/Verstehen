import { afterEach, expect, test, vi } from 'vitest';
import type { OpenedTerminal, PaneKind } from '#lib/api/client.js';
import { closePane, createTab, emptyLayout, type CodeLayoutState } from './layout.js';
import {
	forgetCodeSession,
	getLiveCodeSession,
	closePaneTerminals,
	PaneCloseFailed,
	openPaneTerminal,
	saveLayout,
	setLiveCodeSession
} from './live-terminals.svelte.js';

afterEach(() => forgetCodeSession('s1'));

const noSave = async () => undefined;

function deferredOpen() {
	const calls: string[] = [];
	const closed: string[] = [];
	let resolveOpen: (id: string) => void = () => undefined;
	const gate = new Promise<string>((resolve) => (resolveOpen = resolve));
	const open = async (sessionId: string, paneId: string, kind: PaneKind) => {
		calls.push(paneId);
		return { id: await gate, session_id: sessionId, kind } satisfies OpenedTerminal;
	};
	const close = async (terminalId: string) => void closed.push(terminalId);
	return { calls, closed, resolveOpen, open, close };
}

function reduceToEmpty(layout: CodeLayoutState, paneId: string) {
	return (current: CodeLayoutState) => closePane(current, layout.tabs[0]!.id, paneId);
}

function liveWithOnePane() {
	const layout = createTab(emptyLayout(), 'shell');
	setLiveCodeSession('s1', { folder: '/p', layout });
	return { layout, paneId: layout.tabs[0]!.panes[0]!.id };
}

test('a_remount_during_a_pending_open_reuses_the_in_flight_terminal', async () => {
	const { paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const first = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, noSave);
	const second = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, noSave);
	fake.resolveOpen('t1');
	expect(await first).toBe('t1');
	expect(await second).toBe('t1');
	expect(fake.calls).toEqual([paneId]);
	expect(getLiveCodeSession('s1')!.layout.tabs[0]!.panes[0]!.terminalId).toBe('t1');
});

test('a_terminal_opened_for_a_removed_pane_is_closed', async () => {
	const { layout, paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const pending = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, noSave);
	await vi.waitFor(() => expect(fake.calls).toHaveLength(1));
	const removed: CodeLayoutState = closePane(layout, layout.tabs[0]!.id, paneId);
	setLiveCodeSession('s1', { folder: '/p', layout: removed });
	fake.resolveOpen('t1');
	expect(await pending).toBeNull();
	expect(fake.closed).toEqual(['t1']);
});

test('a_terminal_opened_for_a_forgotten_session_is_closed', async () => {
	const { paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const pending = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, noSave);
	await vi.waitFor(() => expect(fake.calls).toHaveLength(1));
	forgetCodeSession('s1');
	fake.resolveOpen('t1');
	expect(await pending).toBeNull();
	expect(fake.closed).toEqual(['t1']);
});

test('layout_saves_across_remounts_share_one_queue_per_session_and_send_the_newest_layout', async () => {
	const sent: { tabs: unknown[] }[] = [];
	let release: () => void = () => undefined;
	const send = async (_sessionId: string, layout: unknown) => {
		sent.push(layout as { tabs: unknown[] });
		if (sent.length === 1) await new Promise<void>((resolve) => (release = resolve));
	};
	const one = createTab(emptyLayout(), 'shell');
	const two = createTab(one, 'shell');
	const three = closePane(two, two.tabs[0]!.id, two.tabs[0]!.panes[0]!.id);
	setLiveCodeSession('s1', { folder: '/p', layout: one });
	const first = saveLayout('s1', send);
	await vi.waitFor(() => expect(sent).toHaveLength(1));
	setLiveCodeSession('s1', { folder: '/p', layout: two });
	const second = saveLayout('s1', send);
	setLiveCodeSession('s1', { folder: '/p', layout: three });
	void saveLayout('s1', send);
	expect(sent).toHaveLength(1);
	release();
	await first;
	await second;
	expect(sent).toHaveLength(2);
	expect(sent[1]!.tabs).toHaveLength(1);
});

test('a_failed_save_rejects_and_does_not_block_the_next_one', async () => {
	liveWithOnePane();
	const sent: string[] = [];
	await expect(
		saveLayout('s1', async () => {
			throw new Error('offline');
		})
	).rejects.toThrow('offline');
	await saveLayout('s1', async () => void sent.push('ok'));
	expect(sent).toEqual(['ok']);
});

test('a_terminal_opens_only_after_the_layout_with_its_pane_was_saved', async () => {
	const { paneId } = liveWithOnePane();
	const events: string[] = [];
	const open = async (sessionId: string, _paneId: string, kind: PaneKind) => {
		events.push('open');
		return { id: 't1', session_id: sessionId, kind } satisfies OpenedTerminal;
	};
	const send = async () => void events.push('save');
	expect(await openPaneTerminal('s1', paneId, 'shell', open, async () => undefined, send)).toBe(
		't1'
	);
	expect(events).toEqual(['save', 'open']);
});

test('a_failed_save_opens_no_terminal_and_a_retry_saves_again_then_opens', async () => {
	const { paneId } = liveWithOnePane();
	const fake = deferredOpen();
	fake.resolveOpen('t1');
	const failing = async () => {
		throw new Error('offline');
	};
	await expect(
		openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, failing)
	).rejects.toThrow('offline');
	expect(fake.calls).toEqual([]);
	expect(getLiveCodeSession('s1')!.layout.tabs[0]!.panes[0]!.terminalId).toBeNull();
	expect(await openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, noSave)).toBe('t1');
});

test('a_save_requested_during_a_close_waits_until_the_close_and_its_reduced_save_finished', async () => {
	const { layout, paneId } = liveWithOnePane();
	const events: string[] = [];
	let release: () => void = () => undefined;
	const close = async (paneId: string) => {
		await new Promise<void>((resolve) => (release = resolve));
		events.push(`close ${paneId}`);
	};
	const send = async (_sessionId: string, saved: unknown) =>
		void events.push(`save ${(saved as { tabs: unknown[] }).tabs.length}`);
	setLiveCodeSession('s1', { folder: '/p', layout });
	const closing = closePaneTerminals('s1', [paneId], close, reduceToEmpty(layout, paneId), send);
	const switching = saveLayout('s1', send);
	await Promise.resolve();
	expect(events).toEqual([]);
	release();
	await Promise.all([closing, switching]);
	expect(events).toEqual([`close ${paneId}`, 'save 0', 'save 0']);
});

test('a_pane_removed_while_its_layout_is_saving_opens_no_terminal', async () => {
	const { layout, paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const send = async () => {
		setLiveCodeSession('s1', {
			folder: '/p',
			layout: closePane(layout, layout.tabs[0]!.id, paneId)
		});
	};
	expect(await openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close, send)).toBeNull();
	expect(fake.calls).toEqual([]);
});

test('a_failed_pane_close_rejects_keeps_the_pane_and_saves_nothing_and_a_retry_closes_it', async () => {
	const { layout, paneId } = liveWithOnePane();
	const saved: unknown[] = [];
	const send = async (_sessionId: string, value: unknown) => void saved.push(value);
	const reduce = reduceToEmpty(layout, paneId);
	await expect(
		closePaneTerminals(
			's1',
			[paneId],
			async () => {
				throw new Error('offline');
			},
			reduce,
			send
		)
	).rejects.toBeInstanceOf(PaneCloseFailed);
	expect(saved).toEqual([]);
	expect(getLiveCodeSession('s1')!.layout.tabs).toHaveLength(1);
	await closePaneTerminals('s1', [paneId], async () => undefined, reduce, send);
	expect(getLiveCodeSession('s1')!.layout.tabs).toHaveLength(0);
	expect(saved).toHaveLength(1);
});
