import { SvelteMap } from 'svelte/reactivity';
import type { LiveXterm } from './live-xterm.svelte.js';
import { reconcileCodeSession, type ReconciledLayout } from '#lib/api/client.js';
import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import {
	createTab,
	emptyLayout,
	closePaneById,
	findPane,
	fromPersistedLayout,
	hasSavedLayout,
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

interface SessionView {
	mounts: number;
	idleTimer: ReturnType<typeof setTimeout> | null;
}

const MAX_LIVE_XTERM_SESSIONS = 2;
export const IDLE_XTERM_TIMEOUT_MS = 10 * 60 * 1000;
const liveXterms = new SvelteMap<string, SvelteMap<string, LiveXterm>>();
const viewedSessions = new SvelteMap<string, SessionView>();
const liveSessions = new SvelteMap<string, LiveCodeSession>();
const syncs = new SvelteMap<string, Sync>();

function clearIdleTimer(view: SessionView): void {
	if (view.idleTimer === null) return;
	clearTimeout(view.idleTimer);
	view.idleTimer = null;
}

function disposeSessionXterms(sessionId: string): void {
	const terminals = liveXterms.get(sessionId);
	liveXterms.delete(sessionId);
	if (!terminals?.size) return;
	for (const terminal of terminals.values()) terminal.dispose();
	scheduleCleanup();
}

function evictSession(sessionId: string): void {
	const view = viewedSessions.get(sessionId);
	if (view) clearIdleTimer(view);
	viewedSessions.delete(sessionId);
	disposeSessionXterms(sessionId);
}

function scheduleIdleEviction(sessionId: string, view: SessionView): void {
	clearIdleTimer(view);
	view.idleTimer = setTimeout(() => {
		view.idleTimer = null;
		if (viewedSessions.get(sessionId) !== view || view.mounts > 0) return;
		evictSession(sessionId);
	}, IDLE_XTERM_TIMEOUT_MS);
}

function evictUnmountedSessions(): void {
	for (const [sessionId, view] of viewedSessions) {
		if (viewedSessions.size <= MAX_LIVE_XTERM_SESSIONS) break;
		if (view.mounts > 0) continue;
		evictSession(sessionId);
	}
}

export function mountCodeSession(sessionId: string): () => void {
	const view = viewedSessions.get(sessionId) ?? { mounts: 0, idleTimer: null };
	clearIdleTimer(view);
	view.mounts++;
	viewedSessions.delete(sessionId);
	viewedSessions.set(sessionId, view);
	evictUnmountedSessions();
	let unmounted = false;
	return () => {
		if (unmounted) return;
		unmounted = true;
		view.mounts = Math.max(0, view.mounts - 1);
		evictUnmountedSessions();
		if (view.mounts === 0 && viewedSessions.get(sessionId) === view) {
			scheduleIdleEviction(sessionId, view);
		}
	};
}

export function getLiveXterm(
	sessionId: string,
	terminalId: string,
	Xterm: typeof LiveXterm
): LiveXterm {
	let terminals = liveXterms.get(sessionId);
	if (!terminals) {
		terminals = new SvelteMap();
		liveXterms.set(sessionId, terminals);
	}
	let terminal = terminals.get(terminalId);
	if (!terminal) {
		terminal = new Xterm(terminalId, (code) => paneExited(sessionId, terminalId, code));
		terminals.set(terminalId, terminal);
	}
	return terminal;
}

function paneExited(sessionId: string, terminalId: string, code: number | null): void {
	const live = liveSessions.get(sessionId);
	const pane = live?.layout.tabs
		.flatMap((tab) => tab.panes)
		.find((pane) => pane.terminalId === terminalId);
	if (!pane) return;
	if (code === 0) {
		editLayout(sessionId, (layout) => closePaneById(layout, pane.id));
		void syncLayout(sessionId);
	} else {
		editLayout(sessionId, (layout) => markPaneExited(layout, pane.id, code));
	}
}

function disposeRemovedXterms(sessionId: string, layout: CodeLayoutState): void {
	const terminals = liveXterms.get(sessionId);
	if (!terminals) return;
	const kept = new Set(layout.tabs.flatMap((tab) => tab.panes.map((pane) => pane.terminalId)));
	let disposedAny = false;
	for (const [id, terminal] of terminals) {
		if (kept.has(id)) continue;
		terminals.delete(id);
		terminal.dispose();
		disposedAny = true;
	}
	if (terminals.size === 0) liveXterms.delete(sessionId);
	if (disposedAny) scheduleCleanup();
}

export function getLiveCodeSession(sessionId: string): LiveCodeSession | undefined {
	return liveSessions.get(sessionId);
}

export function startLiveCodeSession(sessionId: string, folder: string, layout: CodeLayoutState) {
	liveSessions.set(sessionId, { folder, layout, error: null });
	disposeRemovedXterms(sessionId, layout);
}

/** Start from the server's restore answer; a session never saved gets one shell tab, sent at once. */
export function startRestoredCodeSession(
	sessionId: string,
	folder: string,
	restored: ReconciledLayout
): void {
	if (!hasSavedLayout(restored.layout)) {
		startLiveCodeSession(sessionId, folder, createTab(emptyLayout(), 'shell'));
		void syncLayout(sessionId);
		return;
	}
	startLiveCodeSession(sessionId, folder, fromPersistedLayout(restored.layout));
	applyReconciled(sessionId, restored);
}

export function forgetCodeSession(sessionId: string): void {
	liveSessions.delete(sessionId);
	evictSession(sessionId);
}

/** Replace the session's layout in place; call `syncLayout` to send it. */
export function editLayout(
	sessionId: string,
	update: (layout: CodeLayoutState) => CodeLayoutState
): void {
	const live = liveSessions.get(sessionId);
	if (!live) return;
	const layout = update(live.layout);
	if (layout === live.layout) return;
	liveSessions.set(sessionId, { ...live, layout });
	disposeRemovedXterms(sessionId, layout);
}

/** Apply the answer; panes whose shell exited 0 are closed and the shorter layout is sent. */
function applyReconciled(sessionId: string, { panes }: ReconciledLayout): void {
	let closedAny = false;
	editLayout(sessionId, (layout) => {
		let next = layout;
		for (const result of panes) {
			const pane = findPane(next, result.pane_id);
			if (!pane || result.terminal_id === null) continue;
			if (result.exited && result.exit_code === 0) {
				next = closePaneById(next, result.pane_id);
				closedAny = true;
				continue;
			}
			if (pane.terminalId !== result.terminal_id) {
				next = setPaneTerminal(next, result.pane_id, result.terminal_id, result.notice ?? null);
			}
			if (result.exited && !findPane(next, result.pane_id)?.exited) {
				next = markPaneExited(next, result.pane_id, result.exit_code ?? null);
			}
		}
		return next;
	});
	const live = liveSessions.get(sessionId);
	const failed = panes.find((pane) => pane.error !== null);
	if (live) liveSessions.set(sessionId, { ...live, error: failed?.error ?? null });
	if (closedAny) void syncLayout(sessionId);
}

/** Send the session's layout once; the error message on failure. */
async function sendLayout(sessionId: string, layout: CodeLayoutState): Promise<string | null> {
	try {
		applyReconciled(sessionId, await reconcileCodeSession(sessionId, toPersistedLayout(layout)));
		return null;
	} catch (cause) {
		return cause instanceof Error ? cause.message : 'Could not save the layout.';
	}
}

async function runSync(sessionId: string, sync: Sync): Promise<void> {
	try {
		let failure: string | null;
		do {
			sync.dirty = false;
			const live = liveSessions.get(sessionId);
			if (!live) return;
			failure = await sendLayout(sessionId, live.layout);
		} while (sync.dirty);
		const live = liveSessions.get(sessionId);
		if (live && failure !== null) liveSessions.set(sessionId, { ...live, error: failure });
	} finally {
		syncs.delete(sessionId);
	}
}

/** Send the newest layout, one request in flight; a failure sets `error` and a new call retries. */
export function syncLayout(sessionId: string): Promise<void> {
	const running = syncs.get(sessionId);
	if (running) {
		running.dirty = true;
		return running.done;
	}
	const sync: Sync = { dirty: false, done: Promise.resolve() };
	syncs.set(sessionId, sync);
	sync.done = runSync(sessionId, sync);
	return sync.done;
}
