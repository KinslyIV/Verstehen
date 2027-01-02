export const ROW = '[data-slot=message-scroller-item]';
const SCROLL_PAUSE_MS = 150;
const SCROLL_EPSILON = 0.5;

const maxScrollTop = (viewport: HTMLElement) => viewport.scrollHeight - viewport.clientHeight;

export class ScrollView {
	private scrolledAt = -Infinity;
	private correction: { viewport: HTMLElement; top: number } | undefined;
	private held: { row: HTMLElement; top: number } | undefined;

	get scrollPause(): number {
		return Math.max(0, SCROLL_PAUSE_MS - (performance.now() - this.scrolledAt));
	}

	noteScrollIntent(): void {
		this.scrolledAt = performance.now();
		this.held = undefined;
	}

	/** Returns whether this scroll event was caused by our own layout correction. */
	noteScroll(viewport: HTMLElement): boolean {
		const corrected =
			this.correction?.viewport === viewport && this.correction.top === viewport.scrollTop;
		this.correction = undefined;
		if (!corrected && (!viewport.hasAttribute('data-autoscrolling') || !this.atBottom(viewport))) {
			this.noteScrollIntent();
		}
		return corrected;
	}

	atBottom(viewport: HTMLElement): boolean {
		// Scroll extents are whole pixels, but the scroll offset can be fractional.
		return maxScrollTop(viewport) - viewport.scrollTop <= 1;
	}

	pinToBottom(viewport: HTMLElement): void {
		const before = viewport.scrollTop;
		const overflowAnchor = viewport.style.overflowAnchor;
		viewport.style.overflowAnchor = 'none';
		try {
			viewport.scrollTop = viewport.scrollHeight;
			if (viewport.scrollTop !== before) this.correction = { viewport, top: viewport.scrollTop };
		} finally {
			viewport.style.overflowAnchor = overflowAnchor;
		}
	}

	/** Keeps the bottom or reading row in place before native anchoring resumes. */
	keepingView(viewport: HTMLElement, anchor: HTMLElement | undefined, change: () => void): void {
		const before = viewport.scrollTop;
		const atBottom = this.atBottom(viewport);
		const now = anchor?.getBoundingClientRect().top;
		// Reuse the reading position so subpixel rounding cannot accumulate across batches.
		const top =
			this.held &&
			this.held.row === anchor &&
			now !== undefined &&
			Math.abs(now - this.held.top) < 1
				? this.held.top
				: now;
		this.held = anchor && top !== undefined && !atBottom ? { row: anchor, top } : undefined;
		const overflowAnchor = viewport.style.overflowAnchor;
		viewport.style.overflowAnchor = 'none';
		try {
			change();
			if (atBottom) viewport.scrollTop = viewport.scrollHeight;
			else if (anchor && top !== undefined) {
				const moved = anchor.getBoundingClientRect().top - top;
				if (Math.abs(moved) >= SCROLL_EPSILON) viewport.scrollTop += moved;
			}
			if (viewport.scrollTop !== before) this.correction = { viewport, top: viewport.scrollTop };
		} finally {
			viewport.style.overflowAnchor = overflowAnchor;
		}
	}
}

/** The row to hold still: the first in view with content, else the first in view. */
export function readingRow(inView: HTMLElement[]): HTMLElement | undefined {
	return inView.find((row) => !row.hasAttribute('data-waiting')) ?? inView[0];
}

/** The range of rows reaching into the viewport. */
export function visibleRange(viewport: HTMLElement, rows: HTMLElement[]) {
	const { top, bottom } = viewport.getBoundingClientRect();
	let first = 0;
	let high = rows.length;
	while (first < high) {
		const middle = (first + high) >> 1;
		if (rows[middle]!.getBoundingClientRect().bottom > top) high = middle;
		else first = middle + 1;
	}
	let end = first;
	while (end < rows.length && rows[end]!.getBoundingClientRect().top < bottom) end++;
	return { first, end };
}
