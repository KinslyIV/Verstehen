import { SvelteMap } from 'svelte/reactivity';
import { reconcileCodeSession, type ReconciledLayout } from '#lib/api/client.js';
import {
	findPane,
	markPaneExited,
	setPaneTerminal,
	toPersistedLayout,
	type CodeLayoutState
} from './layout.js';

/** One Code session's layout and terminal ids, shared by every page mount until the app reloads. */
export interface LiveCodeSession {
	folder: string;
	layout: CodeLayoutState;
	error: string | null;
}

interface Sync {
	dirty: boolean;
	done: Promise<void>;
}

const liveSessions = new SvelteMap<string, LiveCodeSession>();
const syncs = new SvelteMap<string, Sync>();

export function getLiveCodeSession(sessionId: string): LiveCodeSession | undefined {
	return liveSessions.get(sessionId);
}

export function startLiveCodeSession(sessionId: string, folder: string, layout: CodeLayoutState) {
	liveSessions.set(sessionId, { folder, layout, error: null });
}

export function forgetCodeSession(sessionId: string): void {
	liveSessions.delete(sessionId);
}

/** Replace the session's layout in place; call `syncLayout` to send it. */
export function editLayout(
	sessionId: string,
	update: (layout: CodeLayoutState) => CodeLayoutState
): void {
	const live = liveSessions.get(sessionId);
	if (!live) return;
	const layout = update(live.layout);
	if (layout !== live.layout) liveSessions.set(sessionId, { ...live, layout });
}

function applyReconciled(sessionId: string, { panes }: ReconciledLayout): void {
	editLayout(sessionId, (layout) => {
		let next = layout;
		for (const result of panes) {
			const pane = findPane(next, result.pane_id);
			if (!pane || result.terminal_id === null) continue;
			if (pane.terminalId !== result.terminal_id) {
				next = setPaneTerminal(next, result.pane_id, result.terminal_id);
			}
			if (result.exited && !findPane(next, result.pane_id)?.exited) {
				next = markPaneExited(next, result.pane_id, null);
			}
		}
		return next;
	});
	const live = liveSessions.get(sessionId);
	const failed = panes.find((pane) => pane.error !== null);
	if (live) liveSessions.set(sessionId, { ...live, error: failed?.error ?? null });
}

async function runSync(sessionId: string, sync: Sync, restartExited: boolean): Promise<void> {
	try {
		do {
			sync.dirty = false;
			const live = liveSessions.get(sessionId);
			if (!live) return;
			const result = await reconcileCodeSession(
				sessionId,
				toPersistedLayout(live.layout),
				restartExited
			);
			restartExited = false;
			applyReconciled(sessionId, result);
		} while (sync.dirty);
	} catch (cause) {
		const live = liveSessions.get(sessionId);
		const error = cause instanceof Error ? cause.message : 'Could not save the layout.';
		if (live) liveSessions.set(sessionId, { ...live, error });
	} finally {
		syncs.delete(sessionId);
	}
}

/** Send the newest layout, one request in flight; a failure sets `error` and a new call retries. */
export function syncLayout(sessionId: string, restartExited = false): Promise<void> {
	const running = syncs.get(sessionId);
	if (running) {
		running.dirty = true;
		return running.done;
	}
	const sync: Sync = { dirty: false, done: Promise.resolve() };
	syncs.set(sessionId, sync);
	sync.done = runSync(sessionId, sync, restartExited);
	return sync.done;
}
