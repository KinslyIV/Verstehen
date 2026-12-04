const ROW = '[data-slot=message-scroller-item]';
const BATCH_ROWS = 2;
const FALLBACK_DELAY_MS = 50;
const measured = new WeakSet<Element>();

/** Draws each unmeasured row for one frame in idle time, so `content-visibility: auto` remembers its
 * real height and the scrollbar stops jumping. Returns a function that stops it. */
export function measureRows(root: ParentNode): () => void {
	const queue = [...root.querySelectorAll<HTMLElement>(ROW)].filter((row) => !measured.has(row));
	let batch: HTMLElement[] = [];
	let pending = 0;
	let frame = 0;
	const hasIdleCallback =
		typeof requestIdleCallback === 'function' && typeof cancelIdleCallback === 'function';
	const schedule = (callback: () => void) =>
		hasIdleCallback
			? requestIdleCallback(callback)
			: window.setTimeout(callback, FALLBACK_DELAY_MS);
	const release = () => {
		for (const row of batch) row.style.contentVisibility = '';
		batch = [];
	};
	const drawNext = () => {
		batch = queue.splice(0, BATCH_ROWS);
		if (!batch.length) return;
		for (const row of batch) {
			row.style.contentVisibility = 'visible';
			measured.add(row);
		}
		frame = requestAnimationFrame(() => {
			frame = requestAnimationFrame(() => {
				release();
				pending = schedule(drawNext);
			});
		});
	};
	pending = schedule(drawNext);
	return () => {
		if (hasIdleCallback) cancelIdleCallback(pending);
		else window.clearTimeout(pending);
		cancelAnimationFrame(frame);
		release();
	};
}
