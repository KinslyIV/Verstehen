import type { FileReference, PreviewKind } from '#lib/api/client.js';
import { selectedText } from '#lib/sidechat/selection.js';
import { SIDE_QUOTE_MAX_CHARS } from '#lib/sidechat/thread.js';

export const MAX_REFERENCE_QUOTE_CHARS = SIDE_QUOTE_MAX_CHARS;
const INTERACTIVE = 'button, input, textarea, select, [role="toolbar"]';

export type FileSelection = {
	text: string;
	page: number | null;
	range: Range;
};

const elementOf = (node: Node) => (node instanceof Element ? node : node.parentElement);

/** The selection when it is non-collapsed and entirely inside the document `viewport`. */
export function fileSelection(
	selection: Selection | null,
	viewport: HTMLElement,
	kind: PreviewKind
): FileSelection | undefined {
	if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
	const range = selection.getRangeAt(0);
	const start = elementOf(range.startContainer);
	const end = elementOf(range.endContainer);
	if (!start || !end || !viewport.contains(start) || !viewport.contains(end)) return;
	if (start.closest(INTERACTIVE) || end.closest(INTERACTIVE)) return;
	const text = kind === 'markdown' ? selectedText(range) : range.toString().trim();
	if (!text) return;
	const page =
		kind === 'pdf'
			? Number(start.closest<HTMLElement>('[data-page-number]')?.dataset.pageNumber) || null
			: null;
	return { text, page, range };
}

export const quoteTooLong = (text: string) => text.length > MAX_REFERENCE_QUOTE_CHARS;

/** The Side chat quote: the passage under a `[name · p. N]` source line, within the quote limit. */
export function sideQuote(name: string, page: number | null, text: string): string {
	const header = `[${name}${page ? ` · p. ${page}` : ''}]\n`;
	return header + text.slice(0, Math.max(0, MAX_REFERENCE_QUOTE_CHARS - header.length));
}

export const referenceOf = (
	path: string,
	name: string,
	selection: Pick<FileSelection, 'text' | 'page'>
): FileReference => ({ path, name, page: selection.page, quote: selection.text });
