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
}

export const MAX_SIDE_PANEL_NOTICES = 3;
export const SIDE_PANEL_NOTICE_MS = 8000;

/** The messages for arrivals in other sessions' side-panel tabs, and the open the learner asked for. */
class SidePanelNotices {
	/** Newest first: at most one per session and tab, at most `MAX_SIDE_PANEL_NOTICES` in all. */
	messages = $state.raw<SidePanelNotice[]>([]);
	/** The place the learner asked to go; the layout takes it once that session's tab can open. */
	request = $state.raw<SidePanelNotice | null>(null);
	/** Arrivals in the session on screen, which its layout settles: open the panel or dot the tab. */
	arrivals = $state.raw<SidePanelNotice[]>([]);
	/** For each session, the tabs holding something the learner has not seen, with the dot's words. */
	private unseen = new SvelteMap<string, SvelteMap<string, string>>();
	/** The sessions on screen, counted: a session shows its own arrivals. */
	private screens = new SvelteMap<string, number>();

	/** Marks the session as on screen until the returned function is called. */
	watch(sessionId: string): () => void {
		this.screens.set(sessionId, (this.screens.get(sessionId) ?? 0) + 1);
		return () => {
			const left = (this.screens.get(sessionId) ?? 1) - 1;
			if (left > 0) this.screens.set(sessionId, left);
			else this.screens.delete(sessionId);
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
		if (this.onScreen(notice.sessionId)) this.arrivals = [...this.arrivals, notice];
		else this.arrivedOffScreen(notice);
	}

	/** The message and the dot for a session that is not on screen. */
	arrivedOffScreen(notice: SidePanelNotice): void {
		const { dot, ...message } = notice;
		this.markUnseen(notice.sessionId, notice.tab, dot ?? notice.label);
		this.show(message);
	}

	/** The arrivals of this session, which the layout now owns. */
	takeArrivals(sessionId: string): SidePanelNotice[] {
		const taken = this.arrivals.filter((item) => item.sessionId === sessionId);
		if (taken.length) this.arrivals = this.arrivals.filter((item) => item.sessionId !== sessionId);
		return taken;
	}

	/** Whether the session has something unseen, in one tab or in any. */
	hasUnseen(sessionId: string, tab?: string): boolean {
		const tabs = this.unseen.get(sessionId);
		return tab === undefined ? Boolean(tabs?.size) : (tabs?.has(tab) ?? false);
	}

	/** The words of a dot: the tab's own, or the first unseen tab's. */
	unseenLabel(sessionId: string, tab?: string): string {
		const tabs = this.unseen.get(sessionId);
		return (tab === undefined ? tabs?.values().next().value : tabs?.get(tab)) ?? '';
	}

	markUnseen(sessionId: string, tab: string, label: string): void {
		let tabs = this.unseen.get(sessionId);
		if (!tabs) this.unseen.set(sessionId, (tabs = new SvelteMap()));
		tabs.set(tab, label);
	}

	markSeen(sessionId: string, tab: string): void {
		const tabs = this.unseen.get(sessionId);
		if (!tabs?.delete(tab)) return;
		if (tabs.size === 0) this.unseen.delete(sessionId);
	}

	/** Forget everything about the tabs whose value starts with `prefix`: their plugin stopped. */
	forgetTabs(prefix: string): void {
		const gone = (item: SidePanelNotice) => item.tab.startsWith(prefix);
		for (const [sessionId, tabs] of [...this.unseen]) {
			for (const tab of [...tabs.keys()]) if (tab.startsWith(prefix)) this.markSeen(sessionId, tab);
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
		} else {
			this.markSeen(sessionId, tab);
			this.dismiss(sessionId, tab);
		}
	}

	show(notice: SidePanelNotice): void {
		this.messages = [notice, ...this.without(notice.sessionId, notice.tab)].slice(
			0,
			MAX_SIDE_PANEL_NOTICES
		);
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
