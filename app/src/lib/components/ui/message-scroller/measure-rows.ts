const ROW = '[data-slot=message-scroller-item]';
const BATCH_ROWS = 2;
const measured = new WeakSet<Element>();

/** Draws each unmeasured row for one frame in idle time, so `content-visibility: auto` remembers its
 * real height and the scrollbar stops jumping. Returns a function that stops it. */
export function measureRows(root: ParentNode): () => void {
	const queue = [...root.querySelectorAll<HTMLElement>(ROW)].filter((row) => !measured.has(row));
	let batch: HTMLElement[] = [];
	let idle = 0;
	let frame = 0;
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
				idle = requestIdleCallback(drawNext);
			});
		});
	};
	idle = requestIdleCallback(drawNext);
	return () => {
		cancelIdleCallback(idle);
		cancelAnimationFrame(frame);
		release();
	};
}
