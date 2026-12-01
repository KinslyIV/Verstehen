import { SvelteMap } from 'svelte/reactivity';
import type { OpenedTerminal, PaneKind } from '#lib/api/client.js';
import { hasPane, setPaneTerminal, toPersistedLayout, type CodeLayoutState } from './layout.js';

export interface LiveCodeSession {
	folder: string;
	layout: CodeLayoutState;
}

type SendLayout = (sessionId: string, layout: unknown) => Promise<void>;

const liveSessions = new SvelteMap<string, LiveCodeSession>();
const pendingOpens = new SvelteMap<string, Promise<string | null>>();
const operationTails = new SvelteMap<string, Promise<unknown>>();
const waitingSaves = new SvelteMap<string, Promise<void>>();

export function getLiveCodeSession(sessionId: string): LiveCodeSession | undefined {
	return liveSessions.get(sessionId);
}

export function setLiveCodeSession(sessionId: string, entry: LiveCodeSession): void {
	liveSessions.set(sessionId, entry);
}

export function forgetCodeSession(sessionId: string): void {
	liveSessions.delete(sessionId);
	operationTails.delete(sessionId);
	waitingSaves.delete(sessionId);
}

/** Layout saves, terminal opens and terminal closes of one session run one at a time, in order. */
function runInOrder<T>(sessionId: string, task: () => Promise<T>): Promise<T> {
	const result = (operationTails.get(sessionId) ?? Promise.resolve()).then(task);
	operationTails.set(
		sessionId,
		result.catch(() => undefined)
	);
	return result;
}

async function sendLatestLayout(sessionId: string, send: SendLayout): Promise<void> {
	const live = liveSessions.get(sessionId);
	if (live) await send(sessionId, toPersistedLayout(live.layout));
}

/** Save the session's newest layout; saves waiting in the queue merge into one. Rejects on failure. */
export function saveLayout(sessionId: string, send: SendLayout): Promise<void> {
	const waiting = waitingSaves.get(sessionId);
	if (waiting) return waiting;
	const save = runInOrder(sessionId, async () => {
		waitingSaves.delete(sessionId);
		await sendLatestLayout(sessionId, send);
	});
	waitingSaves.set(sessionId, save);
	return save;
}

/** A pane's terminal could not be confirmed closed; the pane stays in the layout. */
export class PaneCloseFailed extends Error {}

/** Close the panes' terminals; once confirmed, apply `reduce` to the layout and save it. */
export function closePaneTerminals(
	sessionId: string,
	paneIds: string[],
	closePaneTerminal: (paneId: string) => Promise<void>,
	reduce: (layout: CodeLayoutState) => CodeLayoutState,
	send: SendLayout
): Promise<void> {
	return runInOrder(sessionId, async () => {
		try {
			await Promise.all(paneIds.map(closePaneTerminal));
		} catch (cause) {
			throw new PaneCloseFailed(
				cause instanceof Error ? cause.message : 'Could not close the terminal.'
			);
		}
		const live = liveSessions.get(sessionId);
		if (live) liveSessions.set(sessionId, { ...live, layout: reduce(live.layout) });
		await sendLatestLayout(sessionId, send);
	});
}

/** Open a pane's terminal once, after its layout is saved; a failed save rejects, opening nothing. */
export function openPaneTerminal(
	sessionId: string,
	paneId: string,
	kind: PaneKind,
	open: (sessionId: string, paneId: string, kind: PaneKind) => Promise<OpenedTerminal>,
	close: (terminalId: string) => Promise<void>,
	send: SendLayout
): Promise<string | null> {
	const key = `${sessionId}:${paneId}`;
	const inFlight = pendingOpens.get(key);
	if (inFlight) return inFlight;
	const paneIsLive = () => {
		const live = liveSessions.get(sessionId);
		return live !== undefined && hasPane(live.layout, paneId);
	};
	const opening = runInOrder(sessionId, async () => {
		if (!paneIsLive()) return null;
		await sendLatestLayout(sessionId, send);
		if (!paneIsLive()) return null;
		const opened = await open(sessionId, paneId, kind);
		const live = liveSessions.get(sessionId);
		if (!live || !hasPane(live.layout, paneId)) {
			void close(opened.id).catch(() => undefined);
			return null;
		}
		liveSessions.set(sessionId, {
			...live,
			layout: setPaneTerminal(live.layout, paneId, opened.id)
		});
		return opened.id;
	}).finally(() => pendingOpens.delete(key));
	pendingOpens.set(key, opening);
	return opening;
}
