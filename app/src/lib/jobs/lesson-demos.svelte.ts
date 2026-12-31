import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import type { Entry } from '#lib/api/client.js';
import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
import { asObject } from '#lib/questions/question-input.js';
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

/** One lesson's list of demos for its Demos tab, read from the session's entries.
 * It holds no HTML of its own and its dot never reaches the sidebar.
 */
export class LessonDemos {
	readonly list: LessonDemo[];
	/** The learner's choice; the newest demo while none was made or the chosen one is gone. */
	selectedId = $state<string | null>(null);
	readonly selected: LessonDemo | null;
	private known: SvelteSet<string>;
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
		this.known = new SvelteSet([
			...(announcedDemos.get(sessionId) ?? []),
			...this.list.map((demo) => demo.id)
		]);
		sidePanelNotices.markSeen(sessionId, LESSON_DEMOS_TAB);
	}

	select(id: string): void {
		this.selectedId = id;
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
		announcedDemos.set(this.sessionId, [...this.known]);
		sidePanelNotices.markSeen(this.sessionId, LESSON_DEMOS_TAB);
	}
}
