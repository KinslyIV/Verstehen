/** Across a columns/stacked switch the nodes stay but the scrolling element changes:
 * these helpers put what was on screen back once the new scrollers settle. */

const SCROLLER = '[data-dock-scroll-area], [data-dock-viewport]';

/** The visible box of a scroller's content (inside borders and bars). */
function view(scroller: HTMLElement) {
	const r = scroller.getBoundingClientRect();
	const top = r.top + scroller.clientTop;
	return { top, bottom: top + scroller.clientHeight };
}

/** Scroll the least amount that shows `el` (its top first if it cannot all show), with a margin. */
export function scrollNearest(scroller: HTMLElement, el: Element, margin = 8) {
	if (scroller.scrollHeight <= scroller.clientHeight) return;
	const v = view(scroller);
	const e = el.getBoundingClientRect();
	if (e.top < v.top + margin) scroller.scrollTop -= v.top + margin - e.top;
	else if (e.bottom > v.bottom - margin)
		scroller.scrollTop += Math.min(e.bottom - (v.bottom - margin), e.top - (v.top + margin));
}

/** The focused control inside `root`, only if some of it is visible: scrolling does not blur. */
export function visibleFocused(root: HTMLElement): Element | null {
	const doc = root.ownerDocument;
	const win = doc.defaultView;
	const el = doc.activeElement;
	if (!win || !el || el === root || !root.contains(el)) return null;
	if (win.getComputedStyle(el).visibility === 'hidden') return null;
	const rect = el.getBoundingClientRect();
	let top = Math.max(rect.top, 0),
		bottom = Math.min(rect.bottom, win.innerHeight);
	let left = Math.max(rect.left, 0),
		right = Math.min(rect.right, win.innerWidth);
	for (let p = el.parentElement; p && top < bottom && left < right; p = p.parentElement) {
		const { overflowX, overflowY } = win.getComputedStyle(p);
		if (overflowY && overflowY !== 'visible') {
			const clip = view(p);
			top = Math.max(top, clip.top);
			bottom = Math.min(bottom, clip.bottom);
		}
		if (overflowX && overflowX !== 'visible') {
			const edge = p.getBoundingClientRect().left + p.clientLeft;
			left = Math.max(left, edge);
			right = Math.min(right, edge + p.clientWidth);
		}
	}
	return top < bottom && left < right ? el : null;
}

/** Show the focused control again: each scrolling ancestor, innermost first, up to the dock. */
export function revealFocused(root: HTMLElement) {
	const focused = root.ownerDocument.activeElement;
	if (!focused || focused === root || !root.contains(focused)) return;
	const form = focused.closest('form');
	const keepForm = form && root.contains(form) ? form : null;
	const submit = keepForm?.querySelector('button[type="submit"]') ?? null;
	for (let p = focused.parentElement; p; p = p.parentElement) {
		if (p.matches(SCROLLER)) {
			if (keepForm && keepForm.getBoundingClientRect().height <= p.clientHeight - 16) {
				scrollNearest(p, keepForm);
			} else {
				scrollNearest(p, focused);
				if (submit) {
					const v = view(p);
					const extra = submit.getBoundingClientRect().bottom - (v.bottom - 8);
					const room = focused.getBoundingClientRect().top - (v.top + 8);
					if (extra > 0 && room > 0) p.scrollTop += Math.min(extra, room);
				}
			}
		}
		if (p.hasAttribute('data-dock-viewport')) break;
	}
}

export type Anchor = {
	section: HTMLElement;
	target: Element;
	edge: 'top' | 'bottom';
	inset: number;
};

const READING_BLOCKS =
	'p, li, pre, table, blockquote, h1, h2, h3, h4, h5, h6, img, svg, .katex-display';

/** The innermost block (paragraph, list item, code, media) the view starts inside, else the first
 * one starting in view: after reflow its top is put back where it was, or at the view's top. */
function firstVisible(section: HTMLElement, top: number, bottom: number): Element | null {
	let covering: Element | null = null;
	for (const block of section.querySelectorAll(READING_BLOCKS)) {
		const r = block.getBoundingClientRect();
		if (!r.height) continue;
		if (r.top < top - 1 && r.bottom > top) covering = block;
		else if (r.top >= top - 1 && r.top < bottom) return covering ?? block;
	}
	return covering;
}

function scrollingAncestor(el: HTMLElement): HTMLElement | null {
	for (let p = el.parentElement; p; p = p.parentElement) {
		if (
			p.matches(SCROLLER) &&
			p.scrollHeight > p.clientHeight &&
			p.clientHeight > 0 &&
			/^(auto|scroll)$/.test(p.ownerDocument.defaultView?.getComputedStyle?.(p).overflowY ?? '')
		)
			return p;
		if (p.hasAttribute('data-dock-viewport')) break;
	}
	return null;
}

function visibleOptionAnchor(
	options: HTMLElement | null,
	top: number,
	bottom: number
): Anchor | null {
	if (!options) return null;
	const row = [...options.querySelectorAll('[data-question-row]')].find((el) => {
		const r = el.getBoundingClientRect();
		return r.bottom > top && r.top < bottom;
	});
	return row
		? { section: options, target: row, edge: 'top', inset: row.getBoundingClientRect().top - top }
		: null;
}

/** Capture the question's top visible line, or its end when the learner scrolled to the options. */
export function captureReadingPosition(
	question: HTMLElement,
	options: HTMLElement | null,
	toColumns: boolean
): Anchor[] {
	const scroller = scrollingAncestor(question);
	if (!scroller?.scrollTop) {
		const optionScroller = options ? scrollingAncestor(options) : null;
		if (!optionScroller || optionScroller === scroller || !optionScroller.scrollTop) return [];
		const { top, bottom } = view(optionScroller);
		const anchor = visibleOptionAnchor(options, top, bottom);
		return anchor ? [anchor] : [];
	}
	const { top, bottom } = view(scroller);
	if (question.getBoundingClientRect().bottom <= top) {
		const optionAnchor = visibleOptionAnchor(options, top, bottom);
		if (!toColumns) return optionAnchor ? [optionAnchor] : [];
		return [
			{ section: question, target: question, edge: 'bottom', inset: 8 },
			...(optionAnchor ? [{ ...optionAnchor, inset: 0 }] : [])
		];
	}
	const target = firstVisible(question, top, bottom);
	if (!target) return [];
	const inset = Math.max(target.getBoundingClientRect().top - top, 0);
	return [{ section: question, target, edge: 'top', inset }];
}

export function restoreReadingPosition(anchors: Anchor[]) {
	let lastScroller: HTMLElement | null = null;
	for (const { section, target, edge, inset } of anchors) {
		const scroller = scrollingAncestor(section);
		// If the whole dock scrolls, keep the question ahead of the options.
		if (!scroller || scroller === lastScroller) continue;
		const desired = view(scroller)[edge] + (edge === 'top' ? inset : -inset);
		scroller.scrollTop += target.getBoundingClientRect()[edge] - desired;
		lastScroller = scroller;
	}
}

/** Remember the last scroll position the learner made, ignoring scrolls caused by a resize reflow. */
export function trackReadingPosition(
	question: HTMLElement,
	options: () => HTMLElement | null,
	save: (anchors: Anchor[]) => void
): () => void {
	const viewport = question.closest<HTMLElement>('[data-dock-viewport]');
	if (!viewport) return () => {};
	const doc = question.ownerDocument;
	const width = () => `${doc.documentElement.clientWidth}:${question.clientWidth}`;
	let lastWidth = width();
	const observer = new ResizeObserver(() => {
		lastWidth = width();
	});
	observer.observe(question);
	const onScroll = ({ target }: Event) => {
		if (width() !== lastWidth) return;
		const answers = options();
		if (target === viewport || target === question.closest(SCROLLER)) {
			save(captureReadingPosition(question, answers, true));
		} else if (target instanceof HTMLElement && target === answers?.closest(SCROLLER)) {
			const { top, bottom } = view(target);
			const row = visibleOptionAnchor(answers, top, bottom);
			save(row ? [row] : []);
		}
	};
	viewport.addEventListener('scroll', onScroll, { capture: true, passive: true });
	return () => {
		observer.disconnect();
		viewport.removeEventListener('scroll', onScroll, true);
	};
}

const INPUT_EVENTS = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const;

/** Apply now and every frame until the scrollers stop changing size, the learner acts
 * (wheel, touch, pointer, key), or `maxMs` passes. Returns a cancel. */
export function holdAcrossSwitch(
	root: HTMLElement,
	apply: () => void,
	{
		maxMs = 600,
		stableFrames = 3,
		onStop
	}: { maxMs?: number; stableFrames?: number; onStop?: () => void } = {}
): () => void {
	const doc = root.ownerDocument;
	const win = doc.defaultView;
	let frame = 0;
	let stable = 0;
	let done = false;
	const start = Date.now();
	const signature = () => {
		const w = root.getBoundingClientRect().width;
		let sig = `${w}`;
		const areas = [...root.querySelectorAll<HTMLElement>('[data-dock-scroll-area]')];
		const viewport = root.closest<HTMLElement>('[data-dock-viewport]');
		if (viewport) areas.push(viewport);
		for (const a of areas) sig += `|${a.clientWidth}x${a.clientHeight}:${a.scrollHeight}`;
		return sig;
	};
	const stop = () => {
		if (done) return;
		done = true;
		if (frame) win?.cancelAnimationFrame?.(frame);
		for (const type of INPUT_EVENTS) doc.removeEventListener(type, stop, true);
		onStop?.();
	};
	for (const type of INPUT_EVENTS) doc.addEventListener(type, stop, true);
	apply();
	let last = signature();
	const tick = () => {
		frame = 0;
		if (done) return;
		apply();
		const sig = signature();
		stable = sig === last ? stable + 1 : 0;
		last = sig;
		if (stable >= stableFrames || Date.now() - start > maxMs) return stop();
		frame = win?.requestAnimationFrame?.(tick) ?? 0;
	};
	frame = win?.requestAnimationFrame?.(tick) ?? 0;
	if (!frame) stop();
	return stop;
}
