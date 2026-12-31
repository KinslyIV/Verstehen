/** One thing that arrived in a side-panel tab of a session that is not on screen. */
export interface SidePanelNotice {
	sessionId: string;
	/** The side-panel tab to open. */
	tab: string;
	/** The item inside that tab to show. */
	itemId: string;
	label: string;
}

export const MAX_SIDE_PANEL_NOTICES = 3;
export const SIDE_PANEL_NOTICE_MS = 8000;

/** The messages for arrivals in other sessions' side-panel tabs, and the open the learner asked for. */
class SidePanelNotices {
	/** Newest first: at most one per session and tab, at most `MAX_SIDE_PANEL_NOTICES` in all. */
	messages = $state.raw<SidePanelNotice[]>([]);
	/** The place the learner asked to go; the layout takes it once that session's tab can open. */
	request = $state.raw<SidePanelNotice | null>(null);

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
