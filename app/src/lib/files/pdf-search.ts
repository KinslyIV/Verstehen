import type { PDFDocumentProxy } from 'pdfjs-dist';

export type PageMatches = { page: number; count: number };
export type SearchResult = { pages: PageMatches[]; total: number };

export const normalizeText = (text: string) => text.replace(/\s+/g, ' ').trim().toLowerCase();

/** Counts non-overlapping occurrences of `query` (already normalized) in `text`. */
export function countMatches(text: string, query: string): number {
	if (!query) return 0;
	let count = 0;
	for (let at = text.indexOf(query); at >= 0; at = text.indexOf(query, at + query.length)) count++;
	return count;
}

/** Normalized text per page, extracted lazily and cached for the document's lifetime. */
export class PdfTextIndex {
	private readonly pages = new Map<number, string>();
	private cancelled = false;

	constructor(private readonly doc: PDFDocumentProxy) {}

	cancel(): void {
		this.cancelled = true;
	}

	private async pageText(number: number): Promise<string> {
		const cached = this.pages.get(number);
		if (cached !== undefined) return cached;
		const page = await this.doc.getPage(number);
		const content = await page.getTextContent();
		const text = normalizeText(
			content.items
				.map((item) => ('str' in item ? item.str + (item.hasEOL ? ' ' : '') : ''))
				.join('')
		);
		this.pages.set(number, text);
		return text;
	}

	/** Pages containing `query` in order; null when cancelled midway. */
	async search(query: string): Promise<SearchResult | null> {
		const needle = normalizeText(query);
		const pages: PageMatches[] = [];
		let total = 0;
		if (!needle) return { pages, total };
		for (let number = 1; number <= this.doc.numPages; number++) {
			if (this.cancelled) return null;
			const count = countMatches(await this.pageText(number), needle);
			if (count) {
				pages.push({ page: number, count });
				total += count;
			}
		}
		return { pages, total };
	}
}

/** The 1-based match position that `step` moves to, wrapping around; returns [index, page]. */
export function stepMatch(result: SearchResult, current: number, step: 1 | -1): [number, number] {
	const index = (((current - 1 + step) % result.total) + result.total) % result.total;
	let remaining = index;
	for (const { page, count } of result.pages) {
		if (remaining < count) return [index + 1, page];
		remaining -= count;
	}
	return [1, result.pages[0].page];
}

/** The 1-based page and 0-based occurrence on that page of the 1-based `matchNumber`. */
export function matchLocation(
	result: SearchResult,
	matchNumber: number
): { page: number; occurrence: number } | null {
	let remaining = matchNumber - 1;
	if (remaining < 0) return null;
	for (const { page, count } of result.pages) {
		if (remaining < count) return { page, occurrence: remaining };
		remaining -= count;
	}
	return null;
}

type TextPosition = { node: Text; offset: number };

/** The layer's text normalized like `PdfTextIndex`, with each character's source position (null for a break). */
function layerText(layer: HTMLElement): { text: string; positions: (TextPosition | null)[] } {
	const raw: (TextPosition | null)[] = [];
	let source = '';
	const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
		acceptNode: (node) =>
			node instanceof Element && node.classList.contains('endOfContent')
				? NodeFilter.FILTER_REJECT
				: NodeFilter.FILTER_ACCEPT
	});
	for (let node = walker.nextNode(); node; node = walker.nextNode()) {
		if (node instanceof HTMLBRElement) {
			source += ' ';
			raw.push(null);
		} else if (node instanceof Text) {
			for (let offset = 0; offset < node.length; offset++) {
				source += node.data[offset];
				raw.push({ node, offset });
			}
		}
	}
	let collapsed = '';
	const collapsedPositions: (TextPosition | null)[] = [];
	for (let index = 0; index < source.length; index++) {
		const isSpace = /\s/.test(source[index]);
		if (isSpace && (collapsed === '' || collapsed.endsWith(' '))) continue;
		collapsed += isSpace ? ' ' : source[index];
		collapsedPositions.push(raw[index]);
	}
	if (collapsed.endsWith(' ')) {
		collapsed = collapsed.slice(0, -1);
		collapsedPositions.pop();
	}
	const text = collapsed.toLowerCase();
	if (text.length === collapsed.length) return { text, positions: collapsedPositions };
	const positions: (TextPosition | null)[] = [];
	let previous = 0;
	for (let index = 0; index < collapsed.length; index++) {
		const next = collapsed.slice(0, index + 1).toLowerCase().length;
		for (; previous < next; previous++) positions.push(collapsedPositions[index]);
	}
	return { text, positions };
}

function unwrapMatches(layer: HTMLElement) {
	for (const mark of layer.querySelectorAll('mark.pdf-match')) mark.replaceWith(...mark.childNodes);
	layer.normalize();
}

/** Wraps every match of `query` in a `mark.pdf-match`; returns the first mark of `activeOccurrence`. */
export function highlightPageMatches(
	layer: HTMLElement,
	query: string,
	activeOccurrence: number | null
): HTMLElement | null {
	unwrapMatches(layer);
	const needle = normalizeText(query);
	if (!needle) return null;
	const { text, positions } = layerText(layer);
	const starts: number[] = [];
	for (let at = text.indexOf(needle); at >= 0; at = text.indexOf(needle, at + needle.length))
		starts.push(at);
	let active: HTMLElement | null = null;
	for (let occurrence = starts.length - 1; occurrence >= 0; occurrence--) {
		const spans = new Map<Text, { start: number; end: number }>();
		for (const position of positions.slice(
			starts[occurrence],
			starts[occurrence] + needle.length
		)) {
			if (!position) continue;
			const span = spans.get(position.node);
			if (span) span.end = position.offset + 1;
			else spans.set(position.node, { start: position.offset, end: position.offset + 1 });
		}
		let first: HTMLElement | null = null;
		for (const [node, { start, end }] of [...spans].reverse()) {
			const mark = document.createElement('mark');
			mark.className = 'pdf-match';
			if (occurrence === activeOccurrence) mark.classList.add('pdf-match-active');
			const range = document.createRange();
			range.setStart(node, start);
			range.setEnd(node, end);
			range.surroundContents(mark);
			first = mark;
		}
		if (occurrence === activeOccurrence && first) {
			first.dataset.testid = 'pdf-search-active';
			active = first;
		}
	}
	return active;
}
