import type { SessionItem, SessionKind } from '#lib/api/client.js';
import { clientMode } from '#lib/api/connection.js';
import { creatableKinds } from '#lib/components/new-session-query.js';
import { timeAgo } from './time-ago.js';

/** The session kinds the list shows; empty shows every kind. */
export type KindFilter = readonly SessionKind[];
const storageKey = 'verstehen-session-kind-filter';
const waitingStorageKey = 'verstehen-session-waiting-filter';

export function readWaitingFilter(): boolean {
	try {
		return localStorage.getItem(waitingStorageKey) === 'true';
	} catch {
		return false;
	}
}

export function saveWaitingFilter(waiting: boolean): void {
	try {
		if (waiting) localStorage.setItem(waitingStorageKey, 'true');
		else localStorage.removeItem(waitingStorageKey);
	} catch {
		/* The filter still applies for this visit. */
	}
}

/** Whether the session is idle and waiting for the learner to answer a question or problem. */
export function isWaitingForInput(session: SessionItem): boolean {
	return Boolean(
		!session.busy &&
		!session.compacting &&
		(session.pending_question || (session.kind === 'practice' && session.pending_problem))
	);
}

/** The saved filter; an older single kind or `all` reads as that one kind or none. */
export function readKindFilter(remote = clientMode() === 'remote'): KindFilter {
	try {
		const stored = localStorage.getItem(storageKey) ?? '[]';
		const parsed: unknown = stored.startsWith('[') ? JSON.parse(stored) : [stored];
		const allowed = creatableKinds(remote).map((choice) => choice.mode);
		return Array.isArray(parsed) ? allowed.filter((kind) => parsed.includes(kind)) : [];
	} catch {
		return [];
	}
}

export function saveKindFilter(filter: KindFilter): void {
	try {
		localStorage.setItem(storageKey, JSON.stringify(filter));
	} catch {
		/* The filter still applies for this visit. */
	}
}

/** Whether the sidebar lists the session: a remote client never lists Code sessions. */
export const kindIncludes =
	(filter: KindFilter, remote = clientMode() === 'remote') =>
	(session: SessionItem) =>
		(!remote || session.kind !== 'code') && (filter.length === 0 || filter.includes(session.kind));

/** The filter after a session of `kind` was created: one that would hide it is cleared. */
export const filterAfterCreating = (filter: KindFilter, kind: SessionKind): KindFilter =>
	filter.length === 0 || filter.includes(kind) ? filter : [];

const openFoldersKey = 'verstehen-sidebar-open-folders';

/** The folders the learner left open in this sidebar, remembered on this device. */
export function readOpenFolders(): Set<string> {
	try {
		const stored: unknown = JSON.parse(localStorage.getItem(openFoldersKey) ?? '[]');
		return new Set(Array.isArray(stored) ? stored.filter((id) => typeof id === 'string') : []);
	} catch {
		return new Set();
	}
}

export function saveOpenFolders(ids: ReadonlySet<string>): void {
	try {
		localStorage.setItem(openFoldersKey, JSON.stringify([...ids]));
	} catch {
		/* The folders stay open for this visit. */
	}
}

type SidebarList = 'pinned' | 'archived';
export const sidebarStorageKey = (list: SidebarList) => `verstehen-sidebar-${list}-sessions`;

/** Ordered, device-local shortcuts and archive membership. */
export function readSidebarIds(list: SidebarList): string[] {
	try {
		const stored: unknown = JSON.parse(localStorage.getItem(sidebarStorageKey(list)) ?? '[]');
		return Array.isArray(stored)
			? [...new Set(stored.filter((id): id is string => typeof id === 'string'))]
			: [];
	} catch {
		return [];
	}
}

export function saveSidebarIds(list: SidebarList, ids: readonly string[]): void {
	try {
		localStorage.setItem(sidebarStorageKey(list), JSON.stringify(ids));
	} catch {
		/* The list still applies for this visit. */
	}
}

/** Newest first, preserving the order of the other entries. */
export function toggleSidebarId(ids: readonly string[], id: string): string[] {
	return ids.includes(id) ? ids.filter((item) => item !== id) : [id, ...ids];
}

/** Visible pinned shortcuts in pin order, honoring the active kind filter. */
export function pinnedSessions<T extends SessionItem>(
	sessions: readonly T[],
	pinnedIds: readonly string[],
	include: (session: T) => boolean
): T[] {
	if (pinnedIds.length === 0) return [];
	const byId = new Map<string, T>();
	for (const session of sessions) {
		if (include(session)) byId.set(session.id, session);
	}
	const result: T[] = [];
	for (const id of pinnedIds) {
		const session = byId.get(id);
		if (session) result.push(session);
	}
	return result;
}

/** What the session waits on or is doing, else how long ago: the row's full status. */
export function sessionMeta(session: SessionItem, now: Date): string {
	const ago = timeAgo(session.updated_at, now);
	if (session.compacting) return 'Compacting context';
	if (session.pending_question) return `Waiting for input · ${ago}`;
	if (session.kind === 'practice' && session.pending_problem) return `Problem waiting · ${ago}`;
	return session.busy ? 'Working…' : ago;
}

/** The folders the learner closed during one search; a different query forgets them. */
export interface SearchFolds {
	query: string;
	ids: ReadonlySet<string>;
}

export const noSearchFolds: SearchFolds = { query: '', ids: new Set() };

export const isSearchFolded = (folds: SearchFolds, query: string, id: string) =>
	folds.query === query && folds.ids.has(id);

export function toggleSearchFold(folds: SearchFolds, query: string, id: string): SearchFolds {
	const ids = new Set(folds.query === query ? folds.ids : []);
	if (!ids.delete(id)) ids.add(id);
	return { query, ids };
}

/** Shows a folder that this search closed; a folder already shown is left alone. */
export function unfoldSearchFold(folds: SearchFolds, query: string, id: string): SearchFolds {
	return isSearchFolded(folds, query, id) ? toggleSearchFold(folds, query, id) : folds;
}

/** The row the arrow keys land on: the first or last from nowhere, else one step with wrap-around. */
export function walkIndex(current: number | null, direction: 1 | -1, count: number): number {
	if (current === null || current >= count) return direction === 1 ? 0 : count - 1;
	return (current + direction + count) % count;
}

/** The row's compact time: `5m`, `2h`, `3d`, or the date after a week. */
export function shortTime(iso: string, now: Date): string {
	const ago = timeAgo(iso, now);
	if (ago === 'just now') return 'now';
	if (ago.endsWith(' ago')) return ago.slice(0, -' ago'.length);
	return new Date(iso).toLocaleDateString('en', { month: 'short', day: 'numeric' });
}
