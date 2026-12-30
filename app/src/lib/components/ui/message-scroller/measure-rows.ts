const ROW = '[data-slot=message-scroller-item]';
const BATCH_ROWS = 2;
const measured = new WeakSet<Element>();

/** Lays `rows` out at their real size for two frames, so `content-visibility: auto` remembers it.
 * `done` resolves once they were released; `release` does it early. */
export function drawRows(rows: HTMLElement[]) {
	let frame = 0;
	let settle: () => void;
	const done = new Promise<void>((resolve) => (settle = resolve));
	const release = () => {
		cancelAnimationFrame(frame);
		for (const row of rows) row.style.contentVisibility = '';
		settle();
	};
	for (const row of rows) {
		row.style.contentVisibility = 'visible';
		measured.add(row);
	}
	frame = requestAnimationFrame(() => (frame = requestAnimationFrame(release)));
	return { done, release };
}

/** Draws each unmeasured row in idle time, so the scrollbar stops jumping. Returns a function
 * that stops it. */
export function measureRows(root: ParentNode): () => void {
	const queue = [...root.querySelectorAll<HTMLElement>(`${ROW}:not([data-waiting])`)];
	let drawing: ReturnType<typeof drawRows> | undefined;
	let idle = 0;
	let stopped = false;
	const drawNext = () => {
		const batch: HTMLElement[] = [];
		while (batch.length < BATCH_ROWS && queue.length) {
			const row = queue.shift()!;
			if (!measured.has(row)) batch.push(row);
		}
		if (!batch.length) return;
		drawing = drawRows(batch);
		void drawing.done.then(() => {
			if (!stopped) idle = requestIdleCallback(drawNext);
		});
	};
	idle = requestIdleCallback(drawNext);
	return () => {
		stopped = true;
		cancelIdleCallback(idle);
		drawing?.release();
	};
}
