import { SvelteMap } from 'svelte/reactivity';
import type { OpenedTerminal, PaneKind } from '#lib/api/client.js';
import { createLatestWinsSaver } from './layout-saver.js';
import { hasPane, setPaneTerminal, toPersistedLayout, type CodeLayoutState } from './layout.js';

export interface LiveCodeSession {
	folder: string;
	layout: CodeLayoutState;
}

const liveSessions = new SvelteMap<string, LiveCodeSession>();
const pendingOpens = new SvelteMap<string, Promise<string | null>>();
const layoutSavers = new SvelteMap<string, (layout: CodeLayoutState) => Promise<void>>();

export function getLiveCodeSession(sessionId: string): LiveCodeSession | undefined {
	return liveSessions.get(sessionId);
}

export function setLiveCodeSession(sessionId: string, entry: LiveCodeSession): void {
	liveSessions.set(sessionId, entry);
}

export function forgetCodeSession(sessionId: string): void {
	liveSessions.delete(sessionId);
	layoutSavers.delete(sessionId);
}

/** Open a pane's terminal once across remounts; closed and null if the pane is gone by then. */
export function openPaneTerminal(
	sessionId: string,
	paneId: string,
	kind: PaneKind,
	open: (sessionId: string, paneId: string, kind: PaneKind) => Promise<OpenedTerminal>,
	close: (terminalId: string) => Promise<void>
): Promise<string | null> {
	const key = `${sessionId}:${paneId}`;
	const inFlight = pendingOpens.get(key);
	if (inFlight) return inFlight;
	const opening = (async () => {
		try {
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
		} finally {
			pendingOpens.delete(key);
		}
	})();
	pendingOpens.set(key, opening);
	return opening;
}

/** Save a session's layout: one request in flight per session, then the newest snapshot. */
export function saveLayoutLatestWins(
	sessionId: string,
	layout: CodeLayoutState,
	send: (sessionId: string, layout: unknown) => Promise<void>
): Promise<void> {
	let save = layoutSavers.get(sessionId);
	if (!save) {
		const saver = createLatestWinsSaver<CodeLayoutState>((next) =>
			send(sessionId, toPersistedLayout(next))
		);
		save = saver;
		layoutSavers.set(sessionId, saver);
	}
	return save(layout);
}
