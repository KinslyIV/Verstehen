import { afterEach, expect, test } from 'vitest';
import type { OpenedTerminal, PaneKind } from '#lib/api/client.js';
import { closePane, createTab, emptyLayout, type CodeLayoutState } from './layout.js';
import {
	forgetCodeSession,
	getLiveCodeSession,
	openPaneTerminal,
	saveLayoutLatestWins,
	setLiveCodeSession
} from './live-terminals.svelte.js';

afterEach(() => forgetCodeSession('s1'));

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

function liveWithOnePane() {
	const layout = createTab(emptyLayout(), 'shell');
	setLiveCodeSession('s1', { folder: '/p', layout });
	return { layout, paneId: layout.tabs[0]!.panes[0]!.id };
}

test('a_remount_during_a_pending_open_reuses_the_in_flight_terminal', async () => {
	const { paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const first = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close);
	const second = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close);
	fake.resolveOpen('t1');
	expect(await first).toBe('t1');
	expect(await second).toBe('t1');
	expect(fake.calls).toEqual([paneId]);
	expect(getLiveCodeSession('s1')!.layout.tabs[0]!.panes[0]!.terminalId).toBe('t1');
});

test('a_terminal_opened_for_a_removed_pane_is_closed', async () => {
	const { layout, paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const pending = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close);
	const removed: CodeLayoutState = closePane(layout, layout.tabs[0]!.id, paneId);
	setLiveCodeSession('s1', { folder: '/p', layout: removed });
	fake.resolveOpen('t1');
	expect(await pending).toBeNull();
	expect(fake.closed).toEqual(['t1']);
});

test('a_terminal_opened_for_a_forgotten_session_is_closed', async () => {
	const { paneId } = liveWithOnePane();
	const fake = deferredOpen();
	const pending = openPaneTerminal('s1', paneId, 'shell', fake.open, fake.close);
	forgetCodeSession('s1');
	fake.resolveOpen('t1');
	expect(await pending).toBeNull();
	expect(fake.closed).toEqual(['t1']);
});

test('layout_saves_across_remounts_share_one_queue_per_session', async () => {
	const sent: unknown[] = [];
	let release: () => void = () => undefined;
	const send = async (_sessionId: string, layout: unknown) => {
		sent.push(layout);
		if (sent.length === 1) await new Promise<void>((resolve) => (release = resolve));
	};
	const one = createTab(emptyLayout(), 'shell');
	const two = createTab(one, 'shell');
	const three = closePane(two, two.tabs[0]!.id, two.tabs[0]!.panes[0]!.id);
	const first = saveLayoutLatestWins('s1', one, send);
	void saveLayoutLatestWins('s1', two, send);
	void saveLayoutLatestWins('s1', three, send);
	expect(sent).toHaveLength(1);
	release();
	await first;
	expect(sent).toHaveLength(2);
	expect((sent[1] as { tabs: unknown[] }).tabs).toHaveLength(1);
});
