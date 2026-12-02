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
