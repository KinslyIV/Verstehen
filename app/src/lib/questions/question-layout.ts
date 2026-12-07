/** Adaptive question layout: a pure solver (heights come from a callback) for the card's stacked
 * width and two-column split, and a probe that measures clones off-screen. */

/** One column's measured constraints (px, padding and borders included). */
export interface ColumnSpec {
	/** Hard floor: the larger of 23rem and the widest unbreakable content. */
	min: number;
	/** Preferred floor: also covers a diagram's or image's natural width. */
	preferredMin: number;
	/** Useful maximum: the larger of 70ch, unbreakable content, and media width. */
	max: number;
	/** Column height at a width (px). */
	height(width: number): number;
	/** The measured widths, ascending; when present the solver chooses only among them. */
	widths?: readonly number[];
}

/** `binding`: the available width limited the result, so a wider budget could change it. */
export type QuestionLayout =
	| { kind: 'stacked'; width: number; binding: boolean }
	| {
			kind: 'columns';
			question: number;
			answer: number;
			width: number;
			height: number;
			binding: boolean;
	  };

const HEIGHT_TOLERANCE = 1;
/** Width search granularity (px): coarse steps keep the evaluations few. */
export const WIDTH_STEP = 16;

/** Never below the default; widened to the content, never beyond the available width. */
export function stackedWidth(base: number, need: number, available: number): number {
	return Math.max(base, Math.min(Math.max(base, need), available));
}

/** The question part at least as tall as the answer part, both at the default stacked width. */
export function twoColumnTriggered(questionHeight: number, answerHeight: number): boolean {
	return questionHeight + HEIGHT_TOLERANCE >= answerHeight;
}

/** Ascending widths from min to max at the step, max included. */
export function widthGrid(min: number, max: number, step = WIDTH_STEP): number[] {
	const lo = Math.ceil(min);
	const hi = Math.max(lo, Math.floor(max));
	const out: number[] = [];
	for (let w = lo; w < hi; w += step) out.push(w);
	out.push(hi);
	return out;
}

/** First index in [lo, hi] where a monotone false-to-true predicate holds; hi + 1 if none. */
function firstTrue(lo: number, hi: number, predicate: (i: number) => boolean): number {
	let a = lo;
	let b = hi + 1;
	while (a < b) {
		const mid = (a + b) >> 1;
		if (predicate(mid)) b = mid;
		else a = mid + 1;
	}
	return a;
}

/** Heights never grow as a column widens, so the search is binary, not exhaustive. */
function solveWithFloors(
	q: ColumnSpec,
	a: ColumnSpec,
	qMin: number,
	aMin: number,
	available: number,
	step: number
) {
	if (qMin + aMin > available + 0.5) return null;
	const qMax = Math.max(qMin, Math.min(Math.max(q.max, qMin), available - aMin));
	const aMax = Math.max(aMin, Math.min(Math.max(a.max, aMin), available - qMin));
	const grid = (c: ColumnSpec, lo: number, hi: number) =>
		c.widths ? c.widths.filter((w) => w >= lo - 0.5 && w <= hi + 0.5) : widthGrid(lo, hi, step);
	const qs = grid(q, qMin, qMax);
	const as = grid(a, aMin, aMax);
	if (!qs.length || !as.length) return null;
	const qMemo = new Map<number, number>();
	const aMemo = new Map<number, number>();
	const qh = (i: number) => {
		let h = qMemo.get(i);
		if (h === undefined) qMemo.set(i, (h = q.height(qs[i]!)));
		return h;
	};
	const ah = (j: number) => {
		let h = aMemo.get(j);
		if (h === undefined) aMemo.set(j, (h = a.height(as[j]!)));
		return h;
	};
	const aFor = (i: number) =>
		firstTrue(0, as.length - 1, (j) => as[j]! > available - qs[i]! + 0.5) - 1;
	const iLast = firstTrue(0, qs.length - 1, (i) => aFor(i) < 0) - 1;
	if (iLast < 0) return null;
	// The lowest card height is where the shrinking question side crosses the growing answer side.
	const cost = (i: number) => Math.max(qh(i), ah(aFor(i)));
	const cross = firstTrue(0, iLast, (i) => qh(i) <= ah(aFor(i)));
	let best = Infinity;
	for (const i of [cross - 1, cross]) if (i >= 0 && i <= iLast) best = Math.min(best, cost(i));
	// Then each column narrows as far as it can while still fitting that height.
	const qi = firstTrue(0, qs.length - 1, (i) => qh(i) <= best + HEIGHT_TOLERANCE);
	const aj = firstTrue(0, as.length - 1, (j) => ah(j) <= best + HEIGHT_TOLERANCE);
	const binding = Math.max(q.max, qMin) + Math.max(a.max, aMin) > available + 0.5;
	return { question: qs[qi]!, answer: as[aj]!, height: best, binding };
}

/** Two-column widths, or null when they cannot fit side by side. Preferred floors first,
 * then a question diagram taking the width beside the answer minimum, then hard floors. */
export function solveColumns(q: ColumnSpec, a: ColumnSpec, available: number, step = WIDTH_STEP) {
	const preferred = solveWithFloors(q, a, q.preferredMin, a.preferredMin, available, step);
	if (preferred) return preferred;
	const rest = Math.floor(available - a.min);
	if (q.preferredMin > q.min && q.preferredMin > rest && rest >= q.min) {
		return {
			question: rest,
			answer: a.min,
			height: Math.max(q.height(rest), a.height(a.min)),
			binding: true
		};
	}
	const hard = solveWithFloors(q, a, q.min, a.min, available, step);
	return hard && { ...hard, binding: true };
}

export interface LayoutInput {
	/** Maximum card inner width (px): the transcript width less chrome. */
	available: number;
	/** The default card inner width (px). */
	base: number;
	/** Widest unbreakable content in the stacked layout (px, card inner). */
	stackedNeed: number;
	/** Present only for questions with options. */
	columns?: { triggered: boolean; question: ColumnSpec; answer: ColumnSpec };
}

export function solveQuestionLayout(input: LayoutInput, step = WIDTH_STEP): QuestionLayout {
	if (input.columns?.triggered) {
		const solved = solveColumns(
			input.columns.question,
			input.columns.answer,
			input.available,
			step
		);
		if (solved) return { kind: 'columns', ...solved, width: solved.question + solved.answer };
	}
	const binding =
		!!input.columns?.triggered || Math.max(input.base, input.stackedNeed) > input.available + 0.5;
	return {
		kind: 'stacked',
		width: stackedWidth(input.base, input.stackedNeed, input.available),
		binding
	};
}

/** Padding of the live columns and the probe's boxes: the probe lays content out as the card does. */
export const QUESTION_COLUMN_PAD = 'pl-4 pr-3 pt-3 pb-2';
export const STACKED_AREA_PAD = 'px-4 pt-3';
export const CONFIDENCE_ROW_PAD = 'pt-1.5 pb-3.5';
export const ANSWER_COLUMN_FRAME = 'flex flex-col justify-center';
export const ANSWER_OPTIONS_PAD = 'pl-3 pr-4 pt-3';
/** The answer column's side padding and the space between the columns' contents, as CSS lengths. */
export const ANSWER_COLUMN_INSET_CSS = '1.75rem';
export const COLUMN_GAP_CSS = '1.5rem';

/** The root font size (px) the rem-based geometry scales with. */
export function rootRem(doc: Document | undefined = globalThis.document): number {
	const px = doc ? parseFloat(getComputedStyle(doc.documentElement).fontSize) : NaN;
	return px > 0 ? px : 16;
}

/** The dock container (48rem), its horizontal chrome (px-6 and the card's borders), and the floor. */
export function questionCardGeometry(rem = 16) {
	const container = 48 * rem;
	const chrome = 3 * rem + 2;
	return { container, chrome, base: container - chrome, floor: 23 * rem };
}

/** The widest the dock container may grow: the transcript column, or its set cap (rem; null = none). */
export function dockContainerMax(
	columnWidth: number,
	rem: number,
	transcriptMaxRem: number | null
): number {
	return Math.min(columnWidth, transcriptMaxRem === null ? Infinity : transcriptMaxRem * rem);
}

/** What the measurements depend on besides content and widths: the reading font. */
export function layoutFontKey(style: { fontFamily: string; fontSize: string }): string {
	return `${style.fontFamily}|${style.fontSize}`;
}

export interface QuestionParts {
	/** Where the probe is attached (inherits fonts and variables). */
	root: HTMLElement;
	/** Label, question text and context. */
	question: HTMLElement;
	/** The options list (absent for text-answer questions). */
	options: HTMLElement | null;
	/** The confidence row (quizzes only). */
	confidence: HTMLElement | null;
	/** Where diagrams and images are live, when question and options are stand-ins. */
	media?: { question: HTMLElement; options: HTMLElement | null };
}

/** A rendered diagram's chart svg, never the icons beside it. */
const MEDIA_SVG = '[data-testid="md-mermaid"] .diagram > svg';
const DIAGRAM_BUSY = '[data-testid="md-mermaid"] [aria-busy="true"]';

/** Clones keep the live images' intrinsic sizes even before they decode. */
export function cloneWithImageSizes(live: HTMLElement): Node {
	const clone = live.cloneNode(true) as HTMLElement;
	const liveImages = live.querySelectorAll('img');
	clone.querySelectorAll('img').forEach((img, i) => {
		const source = liveImages[i];
		if (!source?.naturalWidth || img.hasAttribute('width')) return;
		img.setAttribute('width', String(source.naturalWidth));
		img.setAttribute('height', String(source.naturalHeight));
	});
	return clone;
}

const DRAFT_FIELD = 'input:not([type="range"]), textarea, [role="textbox"], [contenteditable]';

/** Typing surfaces (the Other answer field) in a clone, emptied: a draft is never layout content. */
function withoutDrafts(clone: HTMLElement): HTMLElement {
	for (const field of clone.querySelectorAll<HTMLElement>(DRAFT_FIELD)) {
		if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) {
			field.value = '';
			field.removeAttribute('value');
		} else field.replaceChildren();
	}
	return clone;
}

const MEASURE_CH = 70;

function chrome(box: HTMLElement): number {
	const style = getComputedStyle(box);
	return (
		parseFloat(style.paddingLeft) +
		parseFloat(style.paddingRight) +
		parseFloat(style.borderLeftWidth) +
		parseFloat(style.borderRightWidth)
	);
}

/** The horizontal space of the boxes between `media` and `column`: padding, borders, and the fixed
 * siblings and gaps of a flex row (an option's mark). */
function surroundingWidth(media: Element, column: HTMLElement): number {
	let space = 0;
	let child: Element = media;
	for (
		let parent = media.parentElement;
		parent && parent !== column;
		parent = parent.parentElement
	) {
		space += chrome(parent);
		const style = getComputedStyle(parent);
		if (style.display.includes('flex') && !style.flexDirection.startsWith('column')) {
			let items = 0;
			for (const sibling of parent.children) {
				const siblingStyle = getComputedStyle(sibling);
				if (siblingStyle.display === 'none' || /^(absolute|fixed)$/.test(siblingStyle.position))
					continue;
				items++;
				if (sibling !== child && siblingStyle.flexGrow === '0') {
					space += sibling.getBoundingClientRect().width;
				}
			}
			space += (parseFloat(style.columnGap) || 0) * Math.max(items - 1, 0);
		}
		child = parent;
	}
	return space;
}

function hiddenWrapper(doc: Document): HTMLElement {
	const wrapper = doc.createElement('div');
	wrapper.className = 'text-base';
	wrapper.setAttribute('aria-hidden', 'true');
	wrapper.setAttribute('inert', '');
	Object.assign(wrapper.style, {
		position: 'absolute',
		left: '0',
		top: '0',
		width: '0',
		height: '0',
		overflow: 'hidden',
		visibility: 'hidden',
		pointerEvents: 'none',
		contain: 'strict'
	});
	return wrapper;
}

/** The natural width of a rendered diagram: its view box, else its width attribute. */
function diagramWidth(svg: SVGSVGElement): number {
	return svg.viewBox?.baseVal?.width || parseFloat(svg.getAttribute('width') ?? '') || 0;
}

/** Off-screen measurer over clones of the live question parts, memoized per width;
 * dispose() removes it. */
export function createQuestionProbe(parts: QuestionParts, host: HTMLElement = parts.root) {
	const doc = parts.root.ownerDocument;
	const wrapper = hiddenWrapper(doc);
	wrapper.setAttribute('data-question-layout-probe', '');
	const place = (el: HTMLElement) => {
		Object.assign(el.style, {
			position: 'absolute',
			left: '0',
			top: '0',
			boxSizing: 'border-box'
		});
		wrapper.append(el);
		return el;
	};
	const div = (className: string) => {
		const el = doc.createElement('div');
		el.className = className;
		return el;
	};
	// One clone of each part, moved between the two arrangements below.
	const question = cloneWithImageSizes(parts.question) as HTMLElement;
	const options = parts.options
		? withoutDrafts(cloneWithImageSizes(parts.options) as HTMLElement)
		: null;
	const confidence =
		options && parts.confidence ? (parts.confidence.cloneNode(true) as HTMLElement) : null;
	const stackedBox = place(div(STACKED_AREA_PAD));
	const stackedQuestion = div('flow-root');
	const stackedAnswer = div('flow-root');
	stackedBox.append(stackedQuestion, stackedAnswer);
	const questionBox = place(div(QUESTION_COLUMN_PAD));
	let answerBox: HTMLElement | null = null;
	let answerPad: HTMLElement | null = null;
	if (options) {
		answerBox = place(div(ANSWER_COLUMN_FRAME));
		answerPad = div(ANSWER_OPTIONS_PAD);
		answerBox.append(answerPad);
	}
	const arrange = (mode: 'stacked' | 'columns') => {
		const [questionHome, answerHome] =
			mode === 'stacked' ? [stackedQuestion, stackedAnswer] : [questionBox, answerPad];
		questionHome.append(question);
		if (options) answerHome!.append(options);
		if (confidence) {
			confidence.className = CONFIDENCE_ROW_PAD;
			answerHome!.append(confidence);
		}
	};
	arrange('stacked');
	const ch = doc.createElement('div');
	Object.assign(ch.style, { position: 'absolute', width: `${MEASURE_CH}ch`, height: '0' });
	wrapper.append(ch);
	host.append(wrapper);

	const cache = new WeakMap<HTMLElement, Map<number, number>>();
	const height = (box: HTMLElement, width: number) => {
		let byWidth = cache.get(box);
		if (!byWidth) cache.set(box, (byWidth = new Map()));
		const hit = byWidth.get(width);
		if (hit !== undefined) return hit;
		box.style.width = `${width}px`;
		const h = box.getBoundingClientRect().height;
		byWidth.set(width, h);
		return h;
	};
	/** Horizontal overflow at a width: the box's own plus any sideways scroller inside it. */
	const overflowAt = (box: HTMLElement, width: number) => {
		box.style.width = `${width}px`;
		let over = Math.max(0, box.scrollWidth - box.clientWidth);
		for (const el of box.querySelectorAll<HTMLElement>('*')) {
			const d = el.scrollWidth - el.clientWidth;
			if (el.clientWidth <= 0 || d <= over) continue;
			if (/^(auto|scroll)$/.test(getComputedStyle(el).overflowX)) over = d;
		}
		return over;
	};
	/** The narrowest width (at least `start`) at which nothing overflows, with 1px of slack. */
	const unbreakable = (box: HTMLElement, start: number) => {
		const o1 = overflowAt(box, start);
		if (o1 <= 0) return start;
		const w2 = Math.ceil(start + o1) + 1;
		const o2 = overflowAt(box, w2);
		if (o2 <= 0) return w2;
		return o2 < o1 ? Math.ceil(w2 + o2) + 1 : start;
	};
	/** Natural width of diagrams and images, plus every box around them up to the column's edge. */
	const mediaNatural = (box: HTMLElement) => {
		const source = parts.media ?? parts;
		const liveImages =
			box === stackedBox
				? [
						...(source.question?.querySelectorAll('img') ?? []),
						...(source.options?.querySelectorAll('img') ?? [])
					]
				: [
						...((box === questionBox ? source.question : source.options)?.querySelectorAll('img') ??
							[])
					];
		let widest = 0;
		for (const svg of box.querySelectorAll<SVGSVGElement>(MEDIA_SVG)) {
			const natural = diagramWidth(svg);
			if (natural) widest = Math.max(widest, natural + surroundingWidth(svg, box));
		}
		for (const [i, img] of [...box.querySelectorAll('img')].entries()) {
			const natural = liveImages[i]?.naturalWidth || Number(img.getAttribute('width')) || 0;
			if (natural) widest = Math.max(widest, natural + surroundingWidth(img, box));
		}
		return widest ? Math.ceil(widest + chrome(box)) : 0;
	};
	const chPx = ch.getBoundingClientRect().width;

	return {
		stacked: stackedBox,
		/** Question part and answer part heights in the stacked card. */
		stackedHeights(width: number): [number, number] {
			stackedBox.style.width = `${width}px`;
			return [
				stackedQuestion.getBoundingClientRect().height,
				stackedAnswer.getBoundingClientRect().height
			];
		},
		/** Move the parts into the two-column boxes (after stacked measuring). */
		toColumns() {
			arrange('columns');
		},
		question: questionBox,
		answer: answerBox,
		chPx,
		height,
		unbreakable,
		mediaNatural,
		/** Column constraints for the two-column solver. */
		column(box: HTMLElement, floor: number): ColumnSpec {
			const min = Math.max(floor, unbreakable(box, floor));
			const preferredMin = Math.max(min, mediaNatural(box));
			const max = Math.max(preferredMin, Math.ceil(chPx + chrome(box)));
			return { min, preferredMin, max, height: (w) => height(box, Math.round(w)) };
		},
		dispose() {
			wrapper.remove();
		}
	};
}

export interface MeasureOptions {
	/** Maximum card inner width (px). */
	available: number;
	/** Default card inner width (px). */
	base: number;
	/** Column floor (23rem in px). */
	floor: number;
}

/** One column's content-only measurements: everything but the window. */
export interface MeasuredColumn {
	min: number;
	preferredMin: number;
	max: number;
	/** Heights at min, min + WIDTH_STEP, and so on, and max (ascending widths). */
	widths: number[];
	heights: number[];
}

/** Everything that depends only on the content and the reading font, measured once per question. */
export interface QuestionMeasure {
	stackedNeed: number;
	/** Present only for questions with options. */
	columns?: { triggered: boolean; question: MeasuredColumn; answer: MeasuredColumn };
}

type Probe = ReturnType<typeof createQuestionProbe>;

/** A column's height curve: only the stretches where wrapping changes are split further. */
export function heightCurve(widths: number[], height: (w: number) => number): number[] {
	const out = new Array<number>(widths.length);
	const fill = (lo: number, hi: number) => {
		if (hi - lo < 2) return;
		if (Math.abs(out[lo]! - out[hi]!) < HEIGHT_TOLERANCE) {
			for (let i = lo + 1; i < hi; i++) out[i] = out[lo]!;
			return;
		}
		const mid = (lo + hi) >> 1;
		out[mid] = height(widths[mid]!);
		fill(lo, mid);
		fill(mid, hi);
	};
	out[0] = height(widths[0]!);
	if (widths.length > 1) out[widths.length - 1] = height(widths[widths.length - 1]!);
	fill(0, widths.length - 1);
	return out;
}

/** The widths a column's curve is measured at: its grid, plus a diagram's natural width between. */
export function curveWidths(min: number, preferredMin: number, max: number): number[] {
	const widths = widthGrid(min, max);
	const p = Math.ceil(preferredMin);
	if (!widths.includes(p) && p > widths[0]! && p < widths.at(-1)!) {
		widths.splice(
			widths.findIndex((w) => w > p),
			0,
			p
		);
	}
	return widths;
}

/** Height at any width: exact at measured widths, else the measured width below (never an underestimate). */
export function curveHeight(c: MeasuredColumn, width: number): number {
	let lo = 0;
	let hi = c.widths.length - 1;
	while (lo < hi) {
		const mid = (lo + hi + 1) >> 1;
		if (c.widths[mid]! <= width + 0.5) lo = mid;
		else hi = mid - 1;
	}
	return c.heights[lo]!;
}

/** The content-only pass: overflow scans, diagram widths, 70ch, the trigger and the height curves. */
export function measureQuestionContent(
	probe: Probe,
	options: Pick<MeasureOptions, 'base' | 'floor'>
): QuestionMeasure {
	const { base, floor } = options;
	const stackedNeed = Math.max(
		probe.unbreakable(probe.stacked, base),
		probe.mediaNatural(probe.stacked)
	);
	if (!probe.answer) return { stackedNeed };
	const [qh, ah] = probe.stackedHeights(base);
	const triggered = twoColumnTriggered(qh, ah);
	probe.toColumns();
	const column = (box: HTMLElement): MeasuredColumn => {
		const spec = probe.column(box, floor);
		const widths = triggered ? curveWidths(spec.min, spec.preferredMin, spec.max) : [spec.min];
		const heights = triggered ? heightCurve(widths, (w) => probe.height(box, w)) : [0];
		return { min: spec.min, preferredMin: spec.preferredMin, max: spec.max, widths, heights };
	};
	return {
		stackedNeed,
		columns: { triggered, question: column(probe.question), answer: column(probe.answer) }
	};
}

/** Decide the layout for a budget from the measured numbers alone: no DOM reads. */
export function solveMeasured(
	m: QuestionMeasure,
	input: Pick<MeasureOptions, 'available' | 'base'>
): QuestionLayout {
	const spec = (c: MeasuredColumn): ColumnSpec => ({
		min: c.min,
		preferredMin: c.preferredMin,
		max: c.max,
		widths: c.widths,
		height: (w) => curveHeight(c, w)
	});
	return solveQuestionLayout({
		available: input.available,
		base: input.base,
		stackedNeed: m.stackedNeed,
		...(m.columns
			? {
					columns: {
						triggered: m.columns.triggered,
						question: spec(m.columns.question),
						answer: spec(m.columns.answer)
					}
				}
			: {})
	});
}

/** Measure the live parts once and decide. One probe per call; removed after. */
export function measureQuestionLayout(
	parts: QuestionParts,
	options: MeasureOptions,
	host?: HTMLElement
): { layout: QuestionLayout; measure: QuestionMeasure } {
	const probe = createQuestionProbe(parts, host);
	try {
		const measure = measureQuestionContent(probe, options);
		return { layout: solveMeasured(measure, options), measure };
	} finally {
		probe.dispose();
	}
}

/** A persistent measuring box inside `root`; strict containment keeps probes in it
 * from invalidating the page's layout. */
export function createProbeHost(root: HTMLElement): HTMLElement {
	const host = hiddenWrapper(root.ownerDocument);
	host.setAttribute('data-question-layout-host', '');
	root.prepend(host);
	return host;
}

/** What the rendered question is made of: element counts, option text, loaded fonts.
 * Selection marks and drafts in typing fields are excluded. */
export function questionContentFingerprint(
	parts: Pick<QuestionParts, 'question' | 'options'>
): string {
	const options = parts.options;
	let rich = 0;
	let text = options?.textContent?.length ?? 0;
	if (options) {
		for (const el of options.querySelectorAll('.katex, svg, img, code, table')) {
			if (!el.closest(`${DRAFT_FIELD}, [data-option-mark]`)) rich++;
		}
		for (const field of options.querySelectorAll(DRAFT_FIELD)) {
			if (!field.parentElement?.closest(DRAFT_FIELD)) text -= field.textContent?.length ?? 0;
		}
	}
	const fonts = parts.question.ownerDocument?.fonts;
	return `${parts.question.querySelectorAll('*').length}|${rich}|${text}|${fontEpoch(fonts)}`;
}

type FontTracker = { epoch: number; loaded: number; listeners: Set<() => void> };
const fontTrackers = new WeakMap<object, FontTracker>();
function loadedFaces(set: FontFaceSet): number {
	let n = 0;
	const faces = set as FontFaceSet & Iterable<FontFace>;
	if (typeof faces[Symbol.iterator] === 'function') {
		for (const face of faces) if (face.status === 'loaded') n++;
	}
	return n;
}
/** Chrome repeats "loadingdone" for faces loaded long ago, so the epoch moves only when the count grew. */
function fontTracker(set: FontFaceSet | undefined): FontTracker | null {
	if (!set?.addEventListener) return null;
	let t = fontTrackers.get(set);
	if (!t) {
		const tracker: FontTracker = { epoch: 0, loaded: loadedFaces(set), listeners: new Set() };
		fontTrackers.set(set, (t = tracker));
		set.addEventListener('loadingdone', () => {
			const loaded = loadedFaces(set);
			if (loaded === tracker.loaded) return;
			tracker.loaded = loaded;
			tracker.epoch++;
			for (const listener of tracker.listeners) listener();
		});
	}
	return t;
}
function fontEpoch(set: FontFaceSet | undefined): number {
	return fontTracker(set)?.epoch ?? 0;
}
/** Call `listener` when the document newly loaded fonts; returns unsubscribe. */
export function onFontsLoaded(set: FontFaceSet | undefined, listener: () => void): () => void {
	const t = fontTracker(set);
	if (!t) return () => {};
	t.listeners.add(listener);
	return () => {
		t.listeners.delete(listener);
	};
}

/** Rich content still settling: a diagram rendering, an image loading, or web fonts loading. */
export function questionContentReady(parts: Pick<QuestionParts, 'question' | 'options'>): boolean {
	for (const part of [parts.question, parts.options]) {
		if (!part) continue;
		if (part.querySelector(DIAGRAM_BUSY)) return false;
		for (const img of part.querySelectorAll('img')) if (!img.complete) return false;
	}
	return parts.question.ownerDocument?.fonts?.status !== 'loading';
}

/** Solved measurements per question, card kind and reading font, never per width. */
class MeasuredLayouts {
	#entries = new Map<string, { measure: QuestionMeasure; content: string }>();

	get(key: string) {
		return this.#entries.get(key);
	}

	remember(key: string, entry: { measure: QuestionMeasure; content: string }) {
		this.#entries.delete(key);
		this.#entries.set(key, entry);
		if (this.#entries.size > 256) this.#entries.delete(this.#entries.keys().next().value!);
	}
}

export const measuredLayouts = new MeasuredLayouts();
