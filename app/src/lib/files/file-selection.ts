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

const insideTextLayer = (element: Element | null, viewport: HTMLElement) =>
	!!element &&
	viewport.contains(element) &&
	!!element.closest('.textLayer') &&
	!element.closest(INTERACTIVE);

/** The part of a PDF selection inside the text layers: a triple click can spill past the last line. */
function clippedPdfRange(range: Range, viewport: HTMLElement): Range | undefined {
	if (!insideTextLayer(elementOf(range.startContainer), viewport)) return;
	if (insideTextLayer(elementOf(range.endContainer), viewport) && range.endOffset !== 0) {
		return range;
	}
	let last: { node: Text; end: number } | undefined;
	for (const layer of viewport.querySelectorAll('.textLayer')) {
		const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
		for (
			let node = walker.nextNode() as Text | null;
			node;
			node = walker.nextNode() as Text | null
		) {
			if (!range.intersectsNode(node)) continue;
			const from = node === range.startContainer ? range.startOffset : 0;
			const end = node === range.endContainer ? range.endOffset : node.length;
			if (end > from) last = { node, end };
		}
	}
	if (!last) return;
	const clipped = range.cloneRange();
	clipped.setEnd(last.node, last.end);
	return clipped;
}

/** The selected code lines, joined by newlines and without the line-number gutter. */
function codeSelectedText(range: Range): string {
	const holder = document.createElement('div');
	holder.append(range.cloneContents());
	for (const number of holder.querySelectorAll('[data-line-number]')) number.remove();
	const lines = [...holder.querySelectorAll('.code-line')];
	for (const line of lines.slice(0, -1)) line.append('\n');
	return (holder.textContent ?? '').trim();
}

/** The selected PDF text: line breaks and page breaks kept, kerned spans on one line joined. */
function pdfSelectedText(range: Range, viewport: HTMLElement): string {
	let text = '';
	let previous: Element | null = null;
	const newline = () => {
		if (text && !text.endsWith('\n')) text += '\n';
	};
	for (const layer of viewport.querySelectorAll('.textLayer')) {
		if (!range.intersectsNode(layer)) continue;
		newline();
		const rotation = layer.getAttribute('data-main-rotation');
		const vertical = rotation === '90' || rotation === '270';
		const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
		for (let node = walker.nextNode(); node; node = walker.nextNode()) {
			if (!range.intersectsNode(node)) continue;
			if (node instanceof HTMLBRElement) {
				newline();
			} else if (node instanceof Text) {
				const from = node === range.startContainer ? range.startOffset : 0;
				const end = node === range.endContainer ? range.endOffset : node.length;
				if (end <= from) continue;
				const parent = node.parentElement;
				if (parent && previous && parent !== previous && !text.endsWith('\n')) {
					const rect = parent.getBoundingClientRect();
					const before = previous.getBoundingClientRect();
					const lineGap = vertical
						? Math.abs(rect.left - before.left)
						: Math.abs(rect.top - before.top);
					const lineSize = vertical
						? Math.min(rect.width, before.width)
						: Math.min(rect.height, before.height);
					if (rect.height && before.height && lineGap > lineSize * 0.5) newline();
				}
				text += node.data.slice(from, end);
				previous = parent;
			}
		}
	}
	return text.replace(/\n{3,}/g, '\n\n').trim();
}

/** The selection when it is non-collapsed and inside the document `viewport` (PDFs: clipped to their text). */
export function fileSelection(
	selection: Selection | null,
	viewport: HTMLElement,
	kind: PreviewKind
): FileSelection | undefined {
	if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
	let range = selection.getRangeAt(0);
	const start = elementOf(range.startContainer);
	if (kind === 'pdf') {
		const clipped = clippedPdfRange(range, viewport);
		if (!clipped) return;
		range = clipped;
	} else {
		const end = elementOf(range.endContainer);
		if (!start || !end || !viewport.contains(start) || !viewport.contains(end)) return;
		if (start.closest(INTERACTIVE) || end.closest(INTERACTIVE)) return;
	}
	const text =
		kind === 'pdf'
			? pdfSelectedText(range, viewport)
			: kind === 'markdown'
				? selectedText(range)
				: kind === 'code'
					? codeSelectedText(range)
					: range.toString().trim();
	if (!text) return;
	const page =
		kind === 'pdf'
			? Number(start?.closest<HTMLElement>('[data-page-number]')?.dataset.pageNumber) || null
			: null;
	return { text, page, range };
}

export const SIDE_CHAT_LATER = 'Side chat starts after the first lesson step';

export const quoteTooLong = (text: string) => text.length > MAX_REFERENCE_QUOTE_CHARS;

/** `[name · p. N]`: where a Side chat quote or picture comes from. */
export const sideSource = (name: string, page: number | null) =>
	`[${name}${page ? ` · p. ${page}` : ''}]`;

/** The Side chat quote: the passage under its source line, within the quote limit. */
export function sideQuote(name: string, page: number | null, text: string): string {
	const header = `${sideSource(name, page)}\n`;
	return header + text.slice(0, Math.max(0, MAX_REFERENCE_QUOTE_CHARS - header.length));
}

export const referenceOf = (
	path: string,
	name: string,
	selection: Pick<FileSelection, 'text' | 'page'>
): FileReference => ({ path, name, page: selection.page, quote: selection.text });
