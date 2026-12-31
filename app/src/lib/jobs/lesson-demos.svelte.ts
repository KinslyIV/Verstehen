import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import type { Entry } from '#lib/api/client.js';
import { lessonDemoPlacement } from '#lib/layout/lesson-demo-placement.svelte.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { asObject } from '#lib/questions/question-input.js';
import { DemoFrames } from './demo-frames.svelte.js';
import { markerCard } from './jobs.js';

export const LESSON_DEMOS_TAB = 'demos';

export interface LessonDemo {
	/** The id of the delivery marker, which is also the key of its invert setting. */
	id: string;
	title: string;
	html: string;
}

/** The demos a lesson holds, newest first: every delivered card that has a page, as the transcript shows it. */
export function lessonDemosOf(entries: Entry[]): LessonDemo[] {
	const demos: LessonDemo[] = [];
	for (let i = entries.length - 1; i >= 0; i--) {
		const entry = entries[i]!;
		if (entry.kind !== 'marker' || !entry.entry_id) continue;
		if (asObject(entry.details)?.kind !== 'demo') continue;
		const card = markerCard(entry);
		if (card?.type === 'demo' && card.result.html.length > 0)
			demos.push({ id: entry.entry_id, title: card.result.title, html: card.result.html });
	}
	return demos;
}

const sameDemos = (a: LessonDemo[], b: LessonDemo[]) =>
	a.length === b.length &&
	a.every((demo, i) => {
		const other = b[i]!;
		return demo.id === other.id && demo.title === other.title && demo.html === other.html;
	});

/** The demos each lesson has already announced in this window, so returning mid-turn dots none twice. */
export const announcedDemos = new SvelteMap<string, string[]>();

/** Where a demo's one live frame belongs: its card in the conversation, or the Demos tab. */
export type DemoHome = 'conversation' | 'panel';

/** One lesson's demos: the list for its Demos tab, read from the session's entries, and where each demo's
 * one live frame belongs. It holds no HTML of its own and its dot never reaches the sidebar.
 * With the setting on Conversation one demo at a time is docked in the open tab; with Side panel every
 * demo is in the panel unless the learner moved it back for this visit.
 */
export class LessonDemos {
	readonly list: LessonDemo[];
	/** The learner's choice; the newest demo while none was made or the chosen one is gone. */
	selectedId = $state<string | null>(null);
	readonly selected: LessonDemo | null;
	private known: SvelteSet<string>;
	readonly frames: DemoFrames;
	/** Panel setting: the demos the learner moved back to the conversation for this visit. */
	private returned = new SvelteSet<string>();
	/** Conversation setting: the demo docked in the tab while its host (panel, main pane or phone screen) is open. */
	private dockedId = $state<string | null>(null);
	private hostOpen = $state(false);
	private tabWasVisible = false;
	/** A keyboard move names the control that should take focus on the other side. */
	pendingFocus = $state.raw<{ id: string; side: 'card' | 'panel' } | null>(null);
	/** The demo the tab holds: what is docked, or what is chosen in the panel. */
	readonly tabItem: LessonDemo | null;
	/** Arrivals the learner has not seen; one that a rewind removed no longer counts. */
	private unseen = new SvelteSet<string>();
	readonly hasUnseen: boolean;

	/** The demos already in the lesson when it opened are not arrivals. */
	constructor(
		readonly sessionId: string,
		entries: () => Entry[]
	) {
		// Entries change with every streamed update: the same demos stay the same list, so nothing rerenders.
		let latest: LessonDemo[] = [];
		this.list = $derived.by(() => {
			const demos = lessonDemosOf(entries());
			return sameDemos(demos, latest) ? latest : (latest = demos);
		});
		this.hasUnseen = $derived(this.list.some((demo) => this.unseen.has(demo.id)));
		this.selected = $derived(
			this.list.find((demo) => demo.id === this.selectedId) ?? this.list[0] ?? null
		);
		this.tabItem = $derived.by(() => {
			if (lessonDemoPlacement.effective === 'panel')
				return this.inPanel(this.selected?.id)
					? this.selected
					: (this.list.find((demo) => this.inPanel(demo.id)) ?? null);
			return (this.hostOpen && this.list.find((demo) => demo.id === this.dockedId)) || null;
		});
		this.frames = new DemoFrames((id) =>
			this.list.some((demo) => demo.id === id) ? (this.homeOf(id) === 'panel' ? 'panel' : 'card') : null
		);
		this.known = new SvelteSet([
			...(announcedDemos.get(sessionId) ?? []),
			...this.list.map((demo) => demo.id)
		]);
		sidePanelNotices.markSeen(sessionId, LESSON_DEMOS_TAB);
	}

	select(id: string): void {
		this.selectedId = id;
	}

	private inPanel(id: string | undefined): boolean {
		return id !== undefined && this.homeOf(id) === 'panel';
	}

	/** Where the demo belongs now; the phone and an untouched lesson keep every demo in the conversation. */
	homeOf(id: string): DemoHome {
		if (lessonDemoPlacement.effective === 'panel')
			return this.returned.has(id) ? 'conversation' : 'panel';
		return this.hostOpen && this.dockedId === id ? 'panel' : 'conversation';
	}

	/** The learner picked this demo for the tab (its chooser, a card's Show or Move to panel). */
	choose(id: string): void {
		this.returned.delete(id);
		this.dockedId = id;
		this.selectedId = id;
	}

	/** The learner moved a demo back to its card; a keyboard move puts focus on the card's button. */
	moveBack(id: string, keyboard = false): void {
		this.returned.add(id);
		if (this.dockedId === id) this.dockedId = null;
		if (this.selectedId === id) this.selectedId = null;
		this.pendingFocus = keyboard ? { id, side: 'card' } : null;
	}

	/** Asks the layout to open the tab on this demo; a keyboard move puts focus on the tab's button. */
	showInPanel(id: string, keyboard = false): void {
		this.choose(id);
		this.pendingFocus = keyboard ? { id, side: 'panel' } : null;
		sidePanelNotices.request = { sessionId: this.sessionId, tab: LESSON_DEMOS_TAB, itemId: id, label: '' };
	}

	/** Where the tab's host stands: closing the panel (or leaving the phone screen) returns the docked demo,
	 * and a tab that comes to the front docks the demo on show, as the Demos tab always showed one.
	 */
	setView(hostOpen: boolean, tabVisible: boolean): void {
		if (!hostOpen && this.hostOpen) this.dockedId = null;
		this.hostOpen = hostOpen;
		if (tabVisible && !this.tabWasVisible && this.dockedId === null && this.selected)
			this.dockedId = this.selected.id;
		this.tabWasVisible = tabVisible;
	}

	/** The tab is in front: the demo on show stays, whatever arrives. */
	hold(): void {
		if (this.selectedId === null && this.selected) this.selectedId = this.selected.id;
	}

	/** Takes the demos that arrived since it was last asked; `tabAppeared` when the lesson had none before.
	 * Unless the tab is in front, the newest demo is on show when the learner comes back.
	 */
	takeArrival(inFront: boolean): { tabAppeared: boolean } | null {
		const arrived = this.list.filter((demo) => !this.known.has(demo.id));
		if (arrived.length === 0) return null;
		for (const demo of arrived) {
			this.known.add(demo.id);
			this.unseen.add(demo.id);
		}
		if (!inFront) this.selectedId = null;
		return { tabAppeared: arrived.length === this.list.length };
	}

	markSeen(): void {
		this.unseen.clear();
	}

	dispose(): void {
		this.frames.dispose();
		announcedDemos.set(this.sessionId, [...this.known]);
		sidePanelNotices.markSeen(this.sessionId, LESSON_DEMOS_TAB);
	}
}
