import { SvelteMap } from 'svelte/reactivity';
import { clientMode } from '#lib/api/connection.js';

/** One thing that arrived in a side-panel tab of a session. */
export interface SidePanelNotice {
	sessionId: string;
	/** The side-panel tab to open. */
	tab: string;
	/** The item inside that tab to show. */
	itemId: string;
	label: string;
	/** What the tab's dot and the session's row say; the label when absent. */
	dot?: string;
	/** `false` only dots the tab, even when the panel is closed. */
	opens?: boolean;
}

export const MAX_SIDE_PANEL_NOTICES = 3;
export const SIDE_PANEL_NOTICE_MS = 8000;
/** How long an arrival in the session on screen waits for its tab to exist. */
export const PENDING_ARRIVAL_MS = 10000;

/** The messages for arrivals in other sessions' side-panel tabs, and the open the learner asked for. */
class SidePanelNotices {
	/** Newest first: at most one per session and tab, at most `MAX_SIDE_PANEL_NOTICES` in all. */
	messages = $state.raw<SidePanelNotice[]>([]);
	/** The place the learner asked to go; the layout takes it once that session's tab can open. */
	request = $state.raw<SidePanelNotice | null>(null);
	/** Arrivals in the session on screen, which its layout settles: open the panel or dot the tab.
	 * One stays until its tab exists, or until `PENDING_ARRIVAL_MS` passes.
	 */
	arrivals = $state.raw<SidePanelNotice[]>([]);
	/** For each session, the tabs holding something the learner has not seen, with the dot's words.
	 * A tab that is not `onRow` dots only itself, never the session's sidebar row.
	 */
	private unseen = new SvelteMap<string, SvelteMap<string, { label: string; onRow: boolean }>>();
	/** The sessions on screen, counted: a session shows its own arrivals. */
	private screens = new SvelteMap<string, number>();

	/** Marks the session as on screen until the returned function is called. */
	watch(sessionId: string): () => void {
		this.screens.set(sessionId, (this.screens.get(sessionId) ?? 0) + 1);
		return () => {
			const left = (this.screens.get(sessionId) ?? 1) - 1;
			if (left > 0) return void this.screens.set(sessionId, left);
			this.screens.delete(sessionId);
			this.leaveArrivals(sessionId);
		};
	}

	onScreen(sessionId: string): boolean {
		return this.screens.has(sessionId);
	}

	/** Something arrived in a session's tab. A remote client hears nothing; a session on screen settles it
	 * itself; any other session gets a message and a dot.
	 */
	arrived(notice: SidePanelNotice): void {
		if (clientMode() === 'remote') return;
		if (!this.onScreen(notice.sessionId)) return this.arrivedOffScreen(notice);
		this.arrivals = [...this.arrivals, notice];
		setTimeout(() => this.takeArrival(notice), PENDING_ARRIVAL_MS);
	}

	/** The learner left before the layout settled these: they are now arrivals in another session. */
	private leaveArrivals(sessionId: string): void {
		const left = this.arrivals.filter((item) => item.sessionId === sessionId);
		if (left.length === 0) return;
		this.arrivals = this.arrivals.filter((item) => item.sessionId !== sessionId);
		for (const notice of left) this.arrivedOffScreen(notice);
	}

	/** The message and the dot for a session that is not on screen. */
	arrivedOffScreen(notice: SidePanelNotice): void {
		const { dot, ...message } = notice;
		this.markUnseen(notice.sessionId, notice.tab, dot ?? notice.label);
		this.show(message);
	}

	/** The layout settled or dropped this arrival. */
	takeArrival(notice: SidePanelNotice): void {
		if (this.arrivals.includes(notice))
			this.arrivals = this.arrivals.filter((item) => item !== notice);
	}

	/** Whether the session has something unseen, in one tab or in any. */
	hasUnseen(sessionId: string, tab?: string): boolean {
		const tabs = this.unseen.get(sessionId);
		return tab === undefined ? Boolean(tabs?.size) : (tabs?.has(tab) ?? false);
	}

	/** The words of a dot: the tab's own, or the first unseen tab's. */
	unseenLabel(sessionId: string, tab?: string): string {
		const tabs = this.unseen.get(sessionId);
		return (tab === undefined ? tabs?.values().next().value : tabs?.get(tab))?.label ?? '';
	}

	/** Whether the session's sidebar row shows a dot. */
	hasRowDot(sessionId: string): boolean {
		return this.rowDot(sessionId) !== undefined;
	}

	/** The words of the session's sidebar row dot. */
	rowDotLabel(sessionId: string): string {
		return this.rowDot(sessionId)?.label ?? '';
	}

	private rowDot(sessionId: string) {
		return [...(this.unseen.get(sessionId)?.values() ?? [])].find((dot) => dot.onRow);
	}

	markUnseen(sessionId: string, tab: string, label: string, onRow = true): void {
		let tabs = this.unseen.get(sessionId);
		if (!tabs) this.unseen.set(sessionId, (tabs = new SvelteMap()));
		tabs.set(tab, { label, onRow });
	}

	markSeen(sessionId: string, tab: string): void {
		const tabs = this.unseen.get(sessionId);
		if (!tabs?.delete(tab)) return;
		if (tabs.size === 0) this.unseen.delete(sessionId);
	}

	/** Forget everything about the tabs `isGone` accepts: their panel or plugin stopped. */
	forgetTabs(isGone: (tab: string) => boolean): void {
		const gone = (item: SidePanelNotice) => isGone(item.tab);
		for (const [sessionId, tabs] of [...this.unseen]) {
			for (const tab of [...tabs.keys()]) if (isGone(tab)) this.markSeen(sessionId, tab);
		}
		this.messages = this.messages.filter((item) => !gone(item));
		this.arrivals = this.arrivals.filter((item) => !gone(item));
		if (this.request && gone(this.request)) this.request = null;
	}

	/** Forget one tab of a session, or the whole session, with their messages. */
	forget(sessionId: string, tab?: string): void {
		if (tab === undefined) {
			this.unseen.delete(sessionId);
			this.messages = this.messages.filter((item) => item.sessionId !== sessionId);
			this.arrivals = this.arrivals.filter((item) => item.sessionId !== sessionId);
			if (this.request?.sessionId === sessionId) this.request = null;
		} else {
			this.markSeen(sessionId, tab);
			this.dismiss(sessionId, tab);
		}
	}

	/** The latest message of a session replaces its earlier ones, whatever their tab. */
	show(notice: SidePanelNotice): void {
		this.messages = [
			notice,
			...this.messages.filter((item) => item.sessionId !== notice.sessionId)
		].slice(0, MAX_SIDE_PANEL_NOTICES);
	}

	dismiss(sessionId: string, tab: string): void {
		this.messages = this.without(sessionId, tab);
	}

	/** The learner chose to go there: the message is done and the layout is asked to open the tab. */
	open(notice: SidePanelNotice): void {
		this.dismiss(notice.sessionId, notice.tab);
		this.request = notice;
	}

	private without(sessionId: string, tab: string): SidePanelNotice[] {
		return this.messages.filter((item) => item.sessionId !== sessionId || item.tab !== tab);
	}
}

export const sidePanelNotices = new SidePanelNotices();
