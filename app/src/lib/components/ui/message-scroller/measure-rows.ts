import { readingRow, ROW, type ScrollView, visibleRange } from './scroll-view.js';

const MEASURE_BUDGET_MS = 7;
const measured = new WeakSet<HTMLElement>();

/** Lays rows out for two frames so `content-visibility: auto` remembers their heights. */
export function drawRows(
	rows: Iterable<HTMLElement>,
	keepingView: (change: () => void) => void = (change) => change()
) {
	const drawn: { row: HTMLElement; visibility: string }[] = [];
	let frame = 0;
	let settle: () => void;
	const done = new Promise<void>((resolve) => (settle = resolve));
	const release = () => {
		cancelAnimationFrame(frame);
		if (drawn.length) {
			keepingView(() => {
				for (const { row, visibility } of drawn) row.style.contentVisibility = visibility;
				drawn.length = 0;
			});
		}
		settle();
	};
	for (const row of rows) {
		if (row.style.contentVisibility === 'visible') continue;
		drawn.push({ row, visibility: row.style.contentVisibility });
		row.style.contentVisibility = 'visible';
		measured.add(row);
	}
	frame = requestAnimationFrame(() => (frame = requestAnimationFrame(release)));
	return { done, release };
}

/** Measures unmeasured rows nearest the viewport during pauses in scrolling. */
export function measureRows(
	viewport: HTMLElement,
	view: ScrollView,
	onMeasured?: () => void
): () => void {
	const rows = [...viewport.querySelectorAll<HTMLElement>(ROW)];
	const remaining = new Set(
		rows.filter((row) => !measured.has(row) && !row.hasAttribute('data-waiting'))
	);
	let drawing: ReturnType<typeof drawRows> | undefined;
	let idle = 0;
	let timer: ReturnType<typeof setTimeout>;
	let stopped = false;

	function* batch(first: number, end: number, deadline: IdleDeadline) {
		const started = performance.now();
		const distance = (index: number) => Math.max(first - index, index - end + 1, 0);
		const indexes = rows
			.flatMap((row, index) => (remaining.has(row) ? [index] : []))
			.sort((a, b) => distance(a) - distance(b));
		for (const index of indexes) {
			const row = rows[index]!;
			remaining.delete(row);
			if ((index >= first && index < end) || getComputedStyle(row).contentVisibility !== 'auto') {
				measured.add(row);
				continue;
			}
			yield row;
			void row.offsetHeight;
			if (performance.now() - started >= MEASURE_BUDGET_MS || deadline.timeRemaining() <= 0) return;
		}
	}

	const schedule = () => {
		if (stopped) return;
		if (remaining.size) idle = requestIdleCallback(drawNext);
		else onMeasured?.();
	};
	const drawNext = (deadline: IdleDeadline) => {
		const pause = view.scrollPause;
		if (pause > 0) {
			timer = setTimeout(schedule, pause);
			return;
		}
		const { first, end } = visibleRange(viewport, rows);
		const preserveView = (change: () => void) => {
			const range = visibleRange(viewport, rows);
			view.keepingView(viewport, readingRow(rows.slice(range.first, range.end)), change);
		};
		view.keepingView(viewport, readingRow(rows.slice(first, end)), () => {
			drawing = drawRows(batch(first, end, deadline), preserveView);
		});
		void drawing?.done.then(schedule);
	};
	schedule();
	return () => {
		stopped = true;
		cancelIdleCallback(idle);
		clearTimeout(timer);
		drawing?.release();
	};
}
