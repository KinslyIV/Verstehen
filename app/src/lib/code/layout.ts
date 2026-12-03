import type { PaneKind } from '#lib/api/client.js';

/** Matches the backend's `MAX_LAYOUT_TABS`. */
export const MAX_LAYOUT_TABS = 16;

export type SplitDirection = 'right' | 'down';

export interface PersistedCodePane {
	id: string;
	kind: PaneKind;
}

export interface PersistedCodeTab {
	id: string;
	title?: string;
	direction: SplitDirection | null;
	ratio: number;
	panes: PersistedCodePane[];
}

export interface PersistedCodeLayout {
	tabs: PersistedCodeTab[];
	activeTabId: string | null;
}

export interface CodePaneState extends PersistedCodePane {
	terminalId: string | null;
	exited?: boolean;
	exitCode?: number | null;
	notice?: string | null;
}

export interface CodeTabState extends Omit<PersistedCodeTab, 'panes'> {
	panes: CodePaneState[];
}

export interface CodeLayoutState {
	tabs: CodeTabState[];
	activeTabId: string | null;
}

export const DEFAULT_SPLIT_RATIO = 0.5;
export const MIN_SPLIT_RATIO = 0.15;
export const MAX_SPLIT_RATIO = 0.85;

const PANE_LABELS: Record<PaneKind, string> = {
	shell: 'Shell',
	claude: 'Claude Code',
	codex: 'Codex',
	pi: 'Pi'
};

export function paneLabel(kind: PaneKind): string {
	return PANE_LABELS[kind];
}

export function tabLabel(tab: CodeTabState): string {
	const custom = tab.title?.trim();
	if (custom) return custom;
	const labels = new Set(tab.panes.map((pane) => paneLabel(pane.kind)));
	return [...labels].join(' + ') || 'Shell';
}

export function clampSplitRatio(ratio: number): number {
	if (!Number.isFinite(ratio)) return DEFAULT_SPLIT_RATIO;
	return Math.min(MAX_SPLIT_RATIO, Math.max(MIN_SPLIT_RATIO, ratio));
}

export function findPane(state: CodeLayoutState, paneId: string): CodePaneState | undefined {
	return state.tabs.flatMap((tab) => tab.panes).find((pane) => pane.id === paneId);
}

/** True once a layout was saved, even an empty one; null means never initialised. */
export function hasSavedLayout(raw: unknown): boolean {
	return typeof raw === 'object' && raw !== null && Array.isArray((raw as { tabs?: unknown }).tabs);
}

export function emptyLayout(): CodeLayoutState {
	return { tabs: [], activeTabId: null };
}

export function createTab(
	state: CodeLayoutState,
	kind: PaneKind = 'shell',
	terminalId: string | null = null
): CodeLayoutState {
	if (state.tabs.length >= MAX_LAYOUT_TABS) return state;
	const tabId = crypto.randomUUID();
	const tab: CodeTabState = {
		id: tabId,
		direction: null,
		ratio: DEFAULT_SPLIT_RATIO,
		panes: [{ id: crypto.randomUUID(), kind, terminalId }]
	};
	return {
		tabs: [...state.tabs, tab],
		activeTabId: tabId
	};
}

export function selectTab(state: CodeLayoutState, tabId: string): CodeLayoutState {
	if (state.activeTabId === tabId || !state.tabs.some((tab) => tab.id === tabId)) return state;
	return { ...state, activeTabId: tabId };
}

/** Add a second pane to `tabId`; refuses if the tab is missing or already split. */
export function splitPane(
	state: CodeLayoutState,
	tabId: string,
	direction: SplitDirection,
	kind: PaneKind = 'shell',
	terminalId: string | null = null
): CodeLayoutState {
	const index = state.tabs.findIndex((tab) => tab.id === tabId);
	if (index < 0) return state;
	const target = state.tabs[index]!;
	if (target.panes.length >= 2) return state;
	const nextTab: CodeTabState = {
		...target,
		direction,
		ratio: DEFAULT_SPLIT_RATIO,
		panes: [...target.panes, { id: crypto.randomUUID(), kind, terminalId }]
	};
	return {
		...state,
		tabs: state.tabs.with(index, nextTab)
	};
}

export function setSplitRatio(
	state: CodeLayoutState,
	tabId: string,
	ratio: number
): CodeLayoutState {
	const index = state.tabs.findIndex((tab) => tab.id === tabId);
	if (index < 0) return state;
	const target = state.tabs[index]!;
	const clamped = clampSplitRatio(ratio);
	if (target.ratio === clamped) return state;
	return {
		...state,
		tabs: state.tabs.with(index, { ...target, ratio: clamped })
	};
}

export function closeTab(state: CodeLayoutState, tabId: string): CodeLayoutState {
	const index = state.tabs.findIndex((tab) => tab.id === tabId);
	if (index < 0) return state;
	const tabs = state.tabs.filter((tab) => tab.id !== tabId);
	const activeTabId =
		state.activeTabId === tabId
			? (tabs[Math.min(index, tabs.length - 1)]?.id ?? null)
			: state.activeTabId;
	return { tabs, activeTabId };
}

export function closePane(state: CodeLayoutState, tabId: string, paneId: string): CodeLayoutState {
	const index = state.tabs.findIndex((tab) => tab.id === tabId);
	if (index < 0) return state;
	const target = state.tabs[index]!;
	if (!target.panes.some((pane) => pane.id === paneId)) return state;
	if (target.panes.length <= 1) return closeTab(state, tabId);
	const panes = target.panes.filter((pane) => pane.id !== paneId);
	return {
		...state,
		tabs: state.tabs.with(index, {
			...target,
			direction: null,
			ratio: DEFAULT_SPLIT_RATIO,
			panes
		})
	};
}

/** Close a pane whichever tab holds it, exactly as its close button does. */
export function closePaneById(state: CodeLayoutState, paneId: string): CodeLayoutState {
	const tab = state.tabs.find((candidate) => candidate.panes.some((pane) => pane.id === paneId));
	return tab ? closePane(state, tab.id, paneId) : state;
}

export function setPaneTerminal(
	state: CodeLayoutState,
	paneId: string,
	terminalId: string | null,
	notice: string | null = null
): CodeLayoutState {
	return mapPane(state, paneId, (pane) => ({
		...pane,
		terminalId,
		exited: false,
		exitCode: null,
		notice
	}));
}

export function dismissPaneNotice(state: CodeLayoutState, paneId: string): CodeLayoutState {
	return mapPane(state, paneId, (pane) => ({ ...pane, notice: null }));
}

export function markPaneExited(
	state: CodeLayoutState,
	paneId: string,
	exitCode: number | null
): CodeLayoutState {
	return mapPane(state, paneId, (pane) => ({
		...pane,
		exited: true,
		exitCode
	}));
}

function mapPane(
	state: CodeLayoutState,
	paneId: string,
	update: (pane: CodePaneState) => CodePaneState
): CodeLayoutState {
	let changed = false;
	const tabs = state.tabs.map((tab) => {
		const idx = tab.panes.findIndex((pane) => pane.id === paneId);
		if (idx < 0) return tab;
		changed = true;
		return { ...tab, panes: tab.panes.with(idx, update(tab.panes[idx]!)) };
	});
	return changed ? { ...state, tabs } : state;
}

export function toPersistedLayout(state: CodeLayoutState): PersistedCodeLayout {
	return {
		activeTabId: state.activeTabId,
		tabs: state.tabs.map((tab) => ({
			id: tab.id,
			...(tab.title ? { title: tab.title } : {}),
			direction: tab.panes.length === 2 ? (tab.direction ?? 'right') : null,
			ratio: clampSplitRatio(tab.ratio),
			panes: tab.panes.map((pane) => ({ id: pane.id, kind: pane.kind }))
		}))
	};
}

function isPaneKind(value: unknown): value is PaneKind {
	return value === 'shell' || value === 'claude' || value === 'codex' || value === 'pi';
}

function isSplitDirection(value: unknown): value is SplitDirection {
	return value === 'right' || value === 'down';
}

/** Parse stored JSON into runtime layout state, dropping malformed tabs or panes. */
export function fromPersistedLayout(raw: unknown): CodeLayoutState {
	if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return emptyLayout();
	const candidate = raw as Record<string, unknown>;
	if (!Array.isArray(candidate.tabs)) return emptyLayout();
	const seenTabs = new Set<string>();
	const seenPanes = new Set<string>();
	const tabs: CodeTabState[] = [];
	for (const item of candidate.tabs) {
		if (!item || typeof item !== 'object' || Array.isArray(item)) continue;
		const tab = item as Record<string, unknown>;
		if (typeof tab.id !== 'string' || !tab.id || seenTabs.has(tab.id)) continue;
		if (!Array.isArray(tab.panes)) continue;
		const panes: CodePaneState[] = [];
		for (const rawPane of tab.panes) {
			if (panes.length >= 2) break;
			if (!rawPane || typeof rawPane !== 'object' || Array.isArray(rawPane)) continue;
			const pane = rawPane as Record<string, unknown>;
			if (
				typeof pane.id !== 'string' ||
				!pane.id ||
				seenPanes.has(pane.id) ||
				!isPaneKind(pane.kind)
			) {
				continue;
			}
			seenPanes.add(pane.id);
			panes.push({ id: pane.id, kind: pane.kind, terminalId: null });
		}
		if (!panes.length) continue;
		seenTabs.add(tab.id);
		const direction =
			panes.length === 2 ? (isSplitDirection(tab.direction) ? tab.direction : 'right') : null;
		tabs.push({
			id: tab.id,
			...(typeof tab.title === 'string' && tab.title ? { title: tab.title } : {}),
			direction,
			ratio: typeof tab.ratio === 'number' ? clampSplitRatio(tab.ratio) : DEFAULT_SPLIT_RATIO,
			panes
		});
	}
	const rawActive = typeof candidate.activeTabId === 'string' ? candidate.activeTabId : null;
	const activeTabId = rawActive && seenTabs.has(rawActive) ? rawActive : (tabs[0]?.id ?? null);
	return { tabs, activeTabId };
}
