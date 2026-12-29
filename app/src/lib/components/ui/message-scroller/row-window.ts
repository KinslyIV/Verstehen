import { flushSync, getContext, setContext } from 'svelte';

/** Viewport heights beyond the visible area: rows mount within the first and unmount past the second. */
const MOUNT_MARGIN = 2;
const UNMOUNT_MARGIN = 4;
const MEASURE_BATCH = 2;
/** Content that a remount would restart or lose, so its row stays mounted. */
const LIVE = [
	'iframe',
	'video',
	'audio',
	'dialog[open]',
	'[data-testid=demo-card]',
	'[data-testid=plugin-tool-card]'
].join();
/** The learner acting on a row may set state inside it, so the row stays mounted from then on. */
const INTERACTIONS = ['click', 'input', 'change', 'keydown', 'scroll'];

/** One scroller item as the window sees it. */
export interface WindowedRow {
	element: HTMLElement;
	entryId: () => string | undefined;
	/** Rows the transcript always keeps: the newest and the focused one. */
	kept: () => boolean;
	mounted: () => boolean;
	mount: () => void;
	/** Empties the row and holds `height` in its place. */
	unmount: (height: number) => void;
}

/** Keeps the transcript's rows far from the viewport as empty shells of their last height. */
export class RowWindow {
	#rows = new Map<Element, WindowedRow>();
	#far = new Set<WindowedRow>();
	#near = new Set<WindowedRow>();
	#measured = new WeakSet<Element>();
	#touched = new WeakSet<Element>();
	#viewport?: HTMLElement;
	#mountObserver?: IntersectionObserver;
	#unmountObserver?: IntersectionObserver;
	#idle = 0;
	#sweep = 0;
	#carry = 0;

	/** Starts windowing inside `viewport`; returns a function that stops it. */
	attach(viewport: HTMLElement): () => void {
		this.#viewport = viewport;
		let height = 0;
		const resized = new ResizeObserver(() => {
			if (!viewport.clientHeight || viewport.clientHeight === height) return;
			height = viewport.clientHeight;
			this.#observe(height);
		});
		resized.observe(viewport);
		const scroll = () => this.#mountVisible();
		const interact = (event: Event) => {
			const row = (event.target as Element).closest?.('[data-slot=message-scroller-item]');
			if (row) this.#touched.add(row);
		};
		const release = () => this.#scheduleSweep();
		const select = () => {
			this.#mountSelected();
			this.#scheduleSweep();
		};
		viewport.addEventListener('scroll', scroll, { passive: true });
		for (const type of INTERACTIONS) viewport.addEventListener(type, interact, true);
		viewport.addEventListener('focusout', release);
		document.addEventListener('selectionchange', select);
		this.#scheduleMeasure();
		return () => {
			resized.disconnect();
			this.#mountObserver?.disconnect();
			this.#unmountObserver?.disconnect();
			this.#mountObserver = this.#unmountObserver = undefined;
			viewport.removeEventListener('scroll', scroll);
			for (const type of INTERACTIONS) viewport.removeEventListener(type, interact, true);
			viewport.removeEventListener('focusout', release);
			document.removeEventListener('selectionchange', select);
			cancelIdleCallback(this.#idle);
			cancelAnimationFrame(this.#sweep);
			this.#idle = this.#sweep = 0;
			this.#viewport = undefined;
		};
	}

	add(row: WindowedRow): () => void {
		this.#rows.set(row.element, row);
		this.#mountObserver?.observe(row.element);
		this.#unmountObserver?.observe(row.element);
		this.#scheduleMeasure();
		this.#scheduleSweep();
		return () => {
			this.#rows.delete(row.element);
			this.#far.delete(row);
			this.#near.delete(row);
			this.#mountObserver?.unobserve(row.element);
			this.#unmountObserver?.unobserve(row.element);
		};
	}

	/** Mounts an entry's rows at once, so a jump can find its target. */
	reveal(entryId: string): void {
		this.#mount([...this.#rows.values()].filter((row) => row.entryId() === entryId));
	}

	/** Mounts now. A row thought far is observed afresh, so no pending sweep empties it first. */
	#mount(rows: WindowedRow[]) {
		if (!rows.length) return;
		flushSync(() => rows.forEach((row) => row.mount()));
		for (const row of rows) {
			if (!this.#far.delete(row)) continue;
			this.#unmountObserver?.unobserve(row.element);
			this.#unmountObserver?.observe(row.element);
		}
	}

	#observe(height: number) {
		this.#mountObserver?.disconnect();
		this.#unmountObserver?.disconnect();
		this.#near.clear();
		this.#far.clear();
		const options = (screens: number) => ({
			root: this.#viewport,
			rootMargin: `${screens * height}px 0px`
		});
		this.#mountObserver = new IntersectionObserver((entries) => {
			const entering: WindowedRow[] = [];
			for (const { target, isIntersecting } of entries) {
				const row = this.#rows.get(target);
				if (!row) continue;
				if (!isIntersecting) this.#near.delete(row);
				else {
					this.#near.add(row);
					entering.push(row);
				}
			}
			this.#mount(entering);
			this.#scheduleMeasure();
		}, options(MOUNT_MARGIN));
		this.#unmountObserver = new IntersectionObserver((entries) => {
			for (const { target, isIntersecting } of entries) {
				const row = this.#rows.get(target);
				if (!row) continue;
				if (isIntersecting) this.#far.delete(row);
				else this.#far.add(row);
			}
			this.#scheduleSweep();
		}, options(UNMOUNT_MARGIN));
		for (const element of this.#rows.keys()) {
			this.#mountObserver.observe(element);
			this.#unmountObserver.observe(element);
		}
	}

	#stays(row: WindowedRow) {
		const { element } = row;
		const selection = document.getSelection();
		return (
			row.kept() ||
			this.#touched.has(element) ||
			element.contains(document.activeElement) ||
			(!!selection && !selection.isCollapsed && selection.containsNode(element, true)) ||
			element.querySelector(LIVE) !== null
		);
	}

	#scheduleSweep() {
		this.#sweep ||= requestAnimationFrame(() => {
			this.#sweep = 0;
			this.#release(this.#far);
		});
	}

	/** Reads every height before emptying any row, so the layout is computed once. */
	#release(rows: Iterable<WindowedRow>, size = (height: number) => height) {
		const releasing = [...rows]
			.filter((row) => row.mounted() && !this.#stays(row))
			.map((row) => ({ row, height: row.element.getBoundingClientRect().height }))
			.filter(({ height }) => height > 0);
		for (const { row, height } of releasing) {
			this.#measured.add(row.element);
			row.unmount(size(height));
		}
	}

	/** Whole pixels, carrying the remainder so the shells still add up to the rows' height. */
	#wholePixels = (height: number) => {
		const whole = Math.round(height + this.#carry);
		this.#carry += height - whole;
		return whole;
	};

	/** A jump can land past the mounted rows before the observers report; fill the view before paint. */
	#mountVisible() {
		const viewport = this.#viewport;
		const content = viewport?.firstElementChild;
		if (!viewport || !content) return;
		const { top, bottom } = viewport.getBoundingClientRect();
		const children = content.children;
		let low = 0;
		let high = children.length;
		while (low < high) {
			const middle = (low + high) >> 1;
			const child = children[middle]!;
			if (child.getBoundingClientRect().bottom <= top) low = middle + 1;
			else high = middle;
		}
		const visible: WindowedRow[] = [];
		for (let i = low; i < children.length; i++) {
			const child = children[i]!;
			if (child.getBoundingClientRect().top >= bottom) break;
			const row = this.#rows.get(child);
			if (row && !row.mounted()) visible.push(row);
		}
		this.#mount(visible);
	}

	/** A selection keeps every row it covers, so copying it gets all the text. */
	#mountSelected() {
		const selection = document.getSelection();
		if (!selection || selection.isCollapsed) return;
		this.#mount(
			[...this.#rows.values()].filter(
				(row) => !row.mounted() && selection.containsNode(row.element, true)
			)
		);
	}

	/** In idle time, newest first, draws each unseen row once so its shell has its real height. */
	#scheduleMeasure() {
		if (!this.#viewport || this.#idle) return;
		this.#idle = requestIdleCallback((deadline) => {
			this.#idle = 0;
			// A hidden transcript has no layout to measure; showing it reports the rows again.
			if (!this.#viewport?.clientHeight) return;
			const unseen = [...this.#rows.values()]
				.filter((row) => !row.mounted() && !this.#measured.has(row.element))
				.reverse();
			let done = 0;
			while (done < unseen.length && (done === 0 || deadline.timeRemaining() > 8)) {
				const batch = unseen.slice(done, done + MEASURE_BATCH);
				done += batch.length;
				flushSync(() => batch.forEach((row) => row.mount()));
				for (const row of batch) this.#measured.add(row.element);
				// Whole pixels, like scroll positions: a reader above never moves by a fraction.
				this.#release(
					batch.filter((row) => !this.#near.has(row)),
					this.#wholePixels
				);
			}
			if (done < unseen.length) this.#scheduleMeasure();
		});
	}
}

/** A transcript row: its entry, and whether it stays mounted wherever it is. */
export interface RowState {
	entryId: string | undefined;
	kept: boolean;
}

const rowStateKey = Symbol('row state');
export const getRowState = () => getContext<(() => RowState) | undefined>(rowStateKey);
export const setRowState = (state: () => RowState) => setContext(rowStateKey, state);

const rowWindowKey = Symbol('row window');
export const getRowWindow = () => getContext<RowWindow | undefined>(rowWindowKey);
export const setRowWindow = (rowWindow: RowWindow) => setContext(rowWindowKey, rowWindow);
