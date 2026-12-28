/** Fewer lines than this in a clipped scroll area is useless: the whole card scrolls instead. */
export const MIN_VISIBLE_LINES = 3;

/** Sizes in px, measured on the dock's laid-out parts (see `syncDockHeight`). */
export interface DockHeightMeasurements {
	columnHeight: number;
	/** The overlay block outside the viewport: padding, notices, the stats bar. */
	outsideHeight: number;
	/** Everything in the viewport except the card: the reading draft and the collapsed bar. */
	beforeShellHeight: number;
	shellBorderHeight: number;
	/** The card's natural content height. */
	contentHeight: number;
	/** Null when collapsed or showing malformed input. */
	questionHeight: number | null;
	/** The part of the region's height that is never scrollable content. */
	questionPaddingHeight: number;
	/** The least content a clipped scroll area must still show (about three lines). */
	questionMinContentHeight?: number;
	/** The region's uncapped height: hidden scroll overflow added back. Defaults to questionHeight. */
	questionNaturalHeight?: number;
}

/** The space the whole dock may use, and whether the card must scroll as a whole to fit it. */
export function dockHeightBudget(m: DockHeightMeasurements) {
	const available = Math.max(m.columnHeight - 32, 0);
	const viewportMaxHeight = Math.max(available - m.outsideHeight, 0);
	const shellMaxHeight = Math.max(viewportMaxHeight - m.beforeShellHeight, 0);
	const naturalHeight = m.beforeShellHeight + m.shellBorderHeight + m.contentHeight;
	const questionMaxHeight =
		m.questionHeight === null
			? null
			: Math.max(viewportMaxHeight - (naturalHeight - m.questionHeight), 0);
	const scrollWholeContent =
		questionMaxHeight === null
			? naturalHeight > viewportMaxHeight
			: questionMaxHeight <= m.questionPaddingHeight ||
				(questionMaxHeight < (m.questionNaturalHeight ?? m.questionHeight!) - 0.5 &&
					questionMaxHeight < m.questionPaddingHeight + (m.questionMinContentHeight ?? 0));
	return { viewportMaxHeight, shellMaxHeight, questionMaxHeight, scrollWholeContent };
}

const SCROLL_AREA = '[data-dock-scroll-area]';
/** The height-variable region: a two-column row, else the single question scroll area. */
export const DOCK_HEIGHT_REGION = '[data-dock-height-region], [data-dock-scroll-area]';

const pixels = (value: string) => Number.parseFloat(value) || 0;
const height = (element: Element) => element.getBoundingClientRect().height;

function edges(element: Element): number {
	const style = getComputedStyle(element);
	return (
		pixels(style.paddingTop) +
		pixels(style.paddingBottom) +
		pixels(style.borderTopWidth) +
		pixels(style.borderBottomWidth)
	);
}

/** About MIN_VISIBLE_LINES lines of the region's reading text, in px. */
export function minContentHeight(region: HTMLElement): number {
	const prose = region.querySelector('.markdown') ?? region;
	const style = getComputedStyle(prose);
	const line = pixels(style.lineHeight) || pixels(style.fontSize) * 1.5;
	return MIN_VISIBLE_LINES * line;
}

/** The region's height without the current cap: a capped scroll area hides the rest as overflow. */
export function naturalRegionHeight(region: HTMLElement, regionHeight: number): number {
	const areas = region.matches(SCROLL_AREA)
		? [region]
		: [...region.querySelectorAll<HTMLElement>(SCROLL_AREA)];
	let hidden = 0;
	for (const area of areas) hidden = Math.max(hidden, area.scrollHeight - area.clientHeight);
	return regionHeight + hidden;
}

/** The part of the region that is never scrollable content: a scroll area's padding or, for two
 * columns, the costliest column's padding plus everything around its scroller. */
export function regionChrome(region: HTMLElement): number {
	if (region.matches(SCROLL_AREA)) return edges(region);
	let chrome = 0;
	for (const scroller of region.querySelectorAll<HTMLElement>(SCROLL_AREA)) {
		let fixed = edges(scroller);
		for (
			let element: HTMLElement = scroller;
			element.parentElement && element.parentElement !== region;
			element = element.parentElement
		) {
			const parent = element.parentElement;
			fixed += edges(parent);
			for (const sibling of parent.children) if (sibling !== element) fixed += height(sibling);
		}
		chrome = Math.max(chrome, fixed);
	}
	return chrome + edges(region);
}

export interface DockHeightElements {
	/** The overlay block holding the dock, its notices and the stats bar. */
	block: HTMLElement;
	/** Wraps the reading draft and the card; scrolls as a whole when the window is short. */
	viewport: HTMLElement;
	body: HTMLElement;
	card: HTMLElement;
}

/** Read the natural geometry, then write the caps: `--dock-max-h` on the viewport and its overflow. */
export function syncDockHeight(
	{ block, viewport, body, card }: DockHeightElements,
	columnHeight: number,
	expanded: boolean,
	beforeScrollModeChange?: (scrollWholeContent: boolean) => (() => void) | void
) {
	const region = expanded ? card.querySelector<HTMLElement>(DOCK_HEIGHT_REGION) : null;
	const cardStyle = getComputedStyle(card);
	const borders = expanded
		? pixels(cardStyle.borderTopWidth) + pixels(cardStyle.borderBottomWidth)
		: 0;
	const budget = dockHeightBudget({
		columnHeight,
		outsideHeight: Math.max(height(block) - height(viewport), 0),
		beforeShellHeight: Math.max(height(body) - height(card), 0),
		shellBorderHeight: borders,
		contentHeight: Math.max(height(card) - borders, 0),
		questionHeight: region ? height(region) : null,
		questionPaddingHeight: region ? regionChrome(region) : 0,
		questionMinContentHeight: region ? minContentHeight(region) : 0,
		...(region ? { questionNaturalHeight: naturalRegionHeight(region, height(region)) } : {})
	});
	const wasWhole = viewport.style.overflowY === 'auto';
	const after =
		budget.scrollWholeContent !== wasWhole
			? beforeScrollModeChange?.(budget.scrollWholeContent)
			: undefined;
	if (budget.questionMaxHeight === null) viewport.style.removeProperty('--dock-max-h');
	else
		viewport.style.setProperty(
			'--dock-max-h',
			budget.scrollWholeContent ? 'none' : `${budget.questionMaxHeight}px`
		);
	// The areas inside no longer scroll, so they must let the wheel reach the card's scroller.
	if (budget.scrollWholeContent) viewport.style.setProperty('--dock-overscroll', 'auto');
	else viewport.style.removeProperty('--dock-overscroll');
	viewport.style.maxHeight = `${budget.viewportMaxHeight}px`;
	viewport.style.overflowY = budget.scrollWholeContent ? 'auto' : 'visible';
	after?.();
	return budget;
}

/** Remove every cap: the composer, or a dock that is not measured. */
export function clearDockHeight(viewport: HTMLElement) {
	viewport.style.removeProperty('--dock-max-h');
	viewport.style.removeProperty('--dock-overscroll');
	viewport.style.removeProperty('max-height');
	viewport.style.removeProperty('overflow-y');
}
