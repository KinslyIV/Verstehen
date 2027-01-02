import { flushSync } from 'svelte';
import { drawRows } from '#lib/components/ui/message-scroller/measure-rows.js';
import {
	readingRow,
	ROW,
	type ScrollView,
	visibleRange
} from '#lib/components/ui/message-scroller/scroll-view.js';
import type { Entry } from '#lib/api/client.js';

/** Newest entries that mount with their content when a lesson opens. */
export const FIRST_ROWS = 12;
/** Script and layout spent filling rows before a frame is painted; at least one row is filled. */
const FILL_BUDGET_MS = 7;

type Source = {
	entries: () => Entry[];
	/** Index of the first shown entry. */
	from: () => number;
	viewport: () => HTMLElement | null;
};

/** Which shown rows have content. Older rows mount as placeholders and are filled where they will
 * be seen first, then a few each frame, without moving what is being read. Nothing is emptied. */
export class TranscriptFill {
	private filled = $state<Record<string, boolean>>({});
	private openedFrom: number | undefined;

	/** Entries from here on mount with their content: the newest at opening and all appended since.
	 * A transcript reverted to nothing opens again. */
	private readonly bornFrom = $derived.by(() => {
		const count = this.source.entries().length;
		if (count === 0) {
			this.openedFrom = undefined;
			return 0;
		}
		this.openedFrom = Math.min(this.openedFrom ?? Math.max(0, count - FIRST_ROWS), count);
		return this.openedFrom;
	});

	/** Whether any shown row is still a placeholder. */
	readonly filling: boolean = $derived.by(() => {
		const from = this.source.from();
		return this.source
			.entries()
			.slice(from, this.bornFrom)
			.some((_, offset) => this.isWaiting(from + offset));
	});

	constructor(
		private readonly source: Source,
		private readonly view: ScrollView
	) {}

	/** Whether entry `index` is older than those that mounted with their content. */
	isOlder(index: number): boolean {
		return index < this.bornFrom;
	}

	isWaiting(index: number): boolean {
		const id = this.source.entries()[index]?.entry_id;
		return this.isOlder(index) && !!id && !this.filled[id];
	}

	/** Fills the screenful a jump to entry `index` will show, with `above` pixels before it. */
	around(index: number, above: number): void {
		const screen = this.source.viewport()?.clientHeight ?? 0;
		let height = 0;
		for (let i = index; i < this.source.entries().length && height < screen; i++)
			height += this.fillNow(i);
		let before = 0;
		for (let i = index - 1; i >= this.source.from(); i--) {
			if (before >= above && height >= screen) break;
			const added = this.fillNow(i);
			before += added;
			height += added;
		}
	}

	/** Adds older rows above entry `end` through `show`, filling what was in view and then the
	 * screenful nearest to it, without moving what is being read. */
	addAbove(end: number, show: () => void): void {
		const viewport = this.source.viewport();
		if (!viewport) return;
		const inView = rowsInView(viewport);
		const seen = this.indexesOf(inView);
		this.view.keepingView(viewport, readingRow(inView), () => {
			show();
			for (const index of seen) this.fillNow(index);
			let height = 0;
			for (let i = end - 1; i >= this.source.from() && height < viewport.clientHeight; i--)
				height += this.fillNow(i);
		});
	}

	/** Fills the remaining rows, those nearest the view first. Returns a function that stops it. */
	run(): () => void {
		let frame = 0;
		let timer: ReturnType<typeof setTimeout> | undefined;
		const next = () => {
			frame = requestAnimationFrame(
				() =>
					(timer = setTimeout(() => {
						if (this.view.scrollPause === 0) this.fillForAFrame();
						if (this.filling) next();
					}))
			);
		};
		next();
		return () => {
			cancelAnimationFrame(frame);
			clearTimeout(timer);
		};
	}

	private fillForAFrame(): void {
		const viewport = this.source.viewport();
		if (!viewport) return;
		const started = performance.now();
		const inView = rowsInView(viewport);
		const anchor = readingRow(inView);
		const seen = this.indexesOf(inView);
		const first = seen[0] ?? this.source.entries().length;
		const last = seen.at(-1) ?? first;
		const distance = (index: number) => Math.max(first - index, index - last, 0);
		for (const index of this.waiting().sort((a, b) => distance(a) - distance(b))) {
			const id = this.source.entries()[index]!.entry_id!;
			const active = rowsForEntry(viewport, id).filter(
				(row) => !inView.includes(row) && row.checkVisibility?.({ contentVisibilityAuto: true })
			);
			this.view.keepingView(viewport, anchor, () => {
				this.fill(index);
				if (active.length) {
					// Keep Chromium's nearby rows laid out while it remembers their new height.
					drawRows(active, (change) => {
						this.view.keepingView(viewport, readingRow(rowsInView(viewport)), change);
					});
				}
			});
			if (performance.now() - started >= FILL_BUDGET_MS) return;
		}
	}

	private waiting(): number[] {
		const waiting: number[] = [];
		for (let i = this.source.from(); i < this.bornFrom; i++) if (this.isWaiting(i)) waiting.push(i);
		return waiting;
	}

	private fill(index: number): void {
		this.filled[this.source.entries()[index]!.entry_id!] = true;
		flushSync();
	}

	/** Fills entry `index` and lays it out at its real size; returns that height. */
	private fillNow(index: number): number {
		if (this.isWaiting(index)) this.fill(index);
		const id = this.source.entries()[index]?.entry_id;
		const viewport = this.source.viewport();
		if (!id || !viewport) return 0;
		const rows = rowsForEntry(viewport, id);
		drawRows(rows);
		return rows.reduce((height, row) => height + row.offsetHeight, 0);
	}

	/** Indexes of the entries these rows belong to, oldest first. */
	private indexesOf(rows: HTMLElement[]): number[] {
		const ids = rows.map((row) => row.dataset.entryId);
		return this.source
			.entries()
			.flatMap((entry, index) => (entry.entry_id && ids.includes(entry.entry_id) ? [index] : []));
	}
}

/** The rows reaching into the viewport, top to bottom. */
function rowsInView(viewport: HTMLElement): HTMLElement[] {
	const rows = [...viewport.querySelectorAll<HTMLElement>(ROW)];
	const { first, end } = visibleRange(viewport, rows);
	return rows.slice(first, end);
}

function rowsForEntry(viewport: HTMLElement, id: string): HTMLElement[] {
	return [...viewport.querySelectorAll<HTMLElement>(`[data-entry-id="${CSS.escape(id)}"]`)];
}
