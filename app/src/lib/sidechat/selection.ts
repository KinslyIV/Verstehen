import { inlineCode, markdownDestination } from '#lib/markdown/block-text.js';

const SKIPPED =
	'button, input:not([type=checkbox]), textarea, select, dialog, script, style, template, svg, .select-none, [data-selection-skip], [aria-hidden=true]';
const CONTEXT =
	'p, h1, h2, h3, h4, h5, h6, li, ul, ol, blockquote, aside, pre, code, strong, b, em, i, del, s, a, span, td, th, tr, thead, tbody, table';
const ATOMIC = '[data-selection-markdown], .katex';
const CONTAINERS = new Set([
	'DIV',
	'UL',
	'OL',
	'BLOCKQUOTE',
	'ASIDE',
	'TABLE',
	'TBODY',
	'THEAD',
	'TR'
]);

/** The selected tutor text as Markdown: formatting, lists, quotes, formulas, code fences, and whole
 * tables and diagrams (their source) when the selection touches them; no UI labels. */
export function selectedText(range: Range): string {
	return markdown(contextRoot(range), range).trim();
}

/** The outermost element whose Markdown wraps the selection, so formatting around it is kept. */
function contextRoot(range: Range): Element {
	const common = range.commonAncestorContainer;
	let root = common instanceof Element ? common : common.parentElement!;
	while (
		root.parentElement &&
		!root.hasAttribute('data-source-entry-id') &&
		(root.matches(CONTEXT) || root.parentElement.closest(ATOMIC))
	)
		root = root.parentElement;
	return root;
}

function selectedSlice(node: Text, range: Range): string {
	const from = node === range.startContainer ? range.startOffset : 0;
	const to = node === range.endContainer ? range.endOffset : node.length;
	return node.data.slice(from, to);
}

/** Selected visible text inside an element, skipping UI labels and line numbers. */
function plainText(element: Element, range: Range): string {
	const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
	let text = '';
	for (let node = walker.nextNode(); node; node = walker.nextNode()) {
		if (!range.intersectsNode(node) || node.parentElement?.closest(SKIPPED)) continue;
		text += selectedSlice(node as Text, range);
	}
	return text;
}

/** An atomic block counts when it is fully crossed or some of its own text is selected. */
function touches(element: Element, range: Range): boolean {
	if (!range.intersectsNode(element)) return false;
	const whole = document.createRange();
	whole.selectNodeContents(element);
	if (
		range.compareBoundaryPoints(Range.START_TO_START, whole) <= 0 &&
		range.compareBoundaryPoints(Range.END_TO_END, whole) >= 0
	)
		return true;
	const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
	for (let node = walker.nextNode(); node; node = walker.nextNode())
		if (range.intersectsNode(node) && /\S/.test(selectedSlice(node as Text, range))) return true;
	return false;
}

/** Joins Markdown pieces, keeping at most one blank line where block breaks meet. */
function join(parts: string[]): string {
	return parts.reduce((out, part) => {
		if (!part) return out;
		const gap = Math.min(2, Math.max(/\n*$/.exec(out)![0].length, /^\n*/.exec(part)![0].length));
		return out.replace(/\n*$/, '') + '\n'.repeat(out ? gap : 0) + part.replace(/^\n*/, '');
	}, '');
}

const block = (text: string) => (text.trim() ? `\n\n${text.trim()}\n\n` : '');

function wrap(content: string, marker: string): string {
	const [, lead, core, trail] = /^(\s*)([\s\S]*?)(\s*)$/.exec(content)!;
	return core ? `${lead}${marker}${core}${marker}${trail}` : content;
}

function prefixLines(text: string, first: string, rest: string): string {
	return text
		.split('\n')
		.map((line, i) => (i === 0 ? first : line ? rest : rest.trimEnd()) + line)
		.join('\n');
}

function formula(element: Element): string {
	const tex = element.querySelector('annotation[encoding="application/x-tex"]')?.textContent ?? '';
	if (!tex) return '';
	if (element.closest('.katex-display')) return `\n\n$$\n${tex}\n$$\n\n`;
	return tex.startsWith('$') || tex.endsWith('$') ? `$ ${tex} $` : `$${tex}$`;
}

function codeText(pre: Element, range: Range): string {
	const lines = [...pre.querySelectorAll('.code-line')];
	return (
		lines.length
			? lines
					.filter((line) => range.intersectsNode(line))
					.map((line) => plainText(line, range))
					.join('\n')
			: plainText(pre, range)
	).replace(/^\n+|\n+$/g, '');
}

function codeFence(pre: Element, range: Range): string {
	const text = codeText(pre, range);
	if (!text) return '';
	const runs = [...text.matchAll(/^ {0,3}(`+)/gm)].map((match) => match[1].length);
	const fence = '`'.repeat(Math.max(3, ...runs.map((length) => length + 1)));
	const language = pre.closest('[data-language]')?.getAttribute('data-language') ?? '';
	return `\n\n${fence}${language}\n${text}\n${fence}\n\n`;
}

function listItem(item: Element, range: Range, marker: string): string {
	const checkbox = item.querySelector(':scope > input[type=checkbox], :scope > p > input');
	const task = checkbox ? ((checkbox as HTMLInputElement).checked ? '[x] ' : '[ ] ') : '';
	let content = children(item, range).trim();
	if (!item.querySelector(':scope > p')) content = content.replace(/\n{2,}(?=- |\d+\. )/g, '\n');
	return `\n${prefixLines(task + content, marker, ' '.repeat(marker.length))}\n`;
}

function list(element: Element, range: Range): string {
	const items = [...element.children].filter((child) => child.tagName === 'LI');
	const selected = items.filter((item) => range.intersectsNode(item));
	if (!selected.length) return '';
	const start = Number(element.getAttribute('start') ?? 1) + items.indexOf(selected[0]);
	const parts = selected.map((item, i) =>
		listItem(item, range, element.tagName === 'OL' ? `${start + i}. ` : '- ')
	);
	return `\n\n${join(parts).trim()}\n\n`;
}

function children(element: Element, range: Range): string {
	return join(
		[...element.childNodes].map((child) =>
			child instanceof Text && CONTAINERS.has(element.tagName) && !child.data.trim()
				? ''
				: markdown(child, range)
		)
	);
}

/** Escape label text so entities, `C:\`, brackets, and Markdown punctuation survive round-tripping. */
function linkLabelText(text: string): string {
	return text
		.replace(/&/g, '&amp;')
		.replace(/\\/g, '&#92;')
		.replace(/\[/g, '&#91;')
		.replace(/\]/g, '&#93;')
		.replace(/([*_~`<$])/g, '\\$1');
}

function markdown(node: Node, range: Range): string {
	if (!range.intersectsNode(node)) return '';
	if (node instanceof Text) {
		if (node.parentElement?.closest(SKIPPED)) return '';
		const text = selectedSlice(node, range);
		return node.parentElement?.closest('a') ? linkLabelText(text) : text;
	}
	if (!(node instanceof Element)) return '';
	const source = node.getAttribute('data-selection-markdown');
	if (source !== null) return touches(node, range) ? `\n\n${source}\n\n` : '';
	if (node.matches('.katex')) return touches(node, range) ? formula(node) : '';
	if (node.matches('input[type=checkbox]')) return '';
	if (node.matches(SKIPPED) || node.tagName === 'IMG') return '';
	const tag = node.tagName;
	const heading = /^H([1-6])$/.exec(tag);
	if (heading) return block(`${'#'.repeat(Number(heading[1]))} ${children(node, range).trim()}`);
	if (tag === 'PRE') return codeFence(node, range);
	if (tag === 'UL' || tag === 'OL') return list(node, range);
	if (tag === 'LI') return listItem(node, range, '- ');
	if (tag === 'BLOCKQUOTE' || tag === 'ASIDE') {
		const alert = tag === 'ASIDE' ? node.getAttribute('aria-label') : null;
		const label = alert ? node.querySelector(':scope > strong') : null;
		const body = [...node.childNodes].filter((child) => child !== label);
		const content = join(body.map((child) => markdown(child, range))).trim();
		const text = alert ? `[!${alert}]\n${content}` : content;
		return content ? block(prefixLines(text, '> ', '> ')) : '';
	}
	if (tag === 'BR') return '\n';
	if (tag === 'HR') return '\n\n---\n\n';
	if (tag === 'CODE') return inlineCode(plainText(node, range));
	const content = children(node, range);
	if (tag === 'STRONG' || tag === 'B') return wrap(content, '**');
	if (tag === 'EM' || tag === 'I') return wrap(content, '*');
	if (tag === 'DEL' || tag === 'S') return wrap(content, '~~');
	if (tag === 'A') {
		const href = node.getAttribute('href');
		return href && content.trim() ? `[${content}](${markdownDestination(href)})` : content;
	}
	if (tag === 'P' || tag === 'DIV' || tag === 'TR' || tag === 'TABLE') return block(content);
	if (tag === 'TD' || tag === 'TH') return `${content} `;
	return content;
}

/** The entry whose tutor text the selection starts in, clipped to that text (a triple click can spill past
 * its end). Nothing when it starts outside tutor text or ends in another tutor text. */
export function selectionSource(
	selection: Selection | null,
	viewport: HTMLElement
): { entryId: string; range: Range } | undefined {
	if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
	const range = selection.getRangeAt(0);
	const sourceOf = (node: Node) =>
		(node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>(
			'[data-source-entry-id]'
		);
	const start = sourceOf(range.startContainer);
	if (!start || !viewport.contains(start)) return;
	const end = sourceOf(range.endContainer);
	if (end && end !== start) {
		const spill = document.createRange();
		spill.setStart(end, 0);
		spill.setEnd(range.endContainer, range.endOffset);
		if (selectedText(spill)) return;
	}
	const clipped = range.cloneRange();
	if (!end || end !== start) clipped.setEnd(start, start.childNodes.length);
	return { entryId: start.dataset.sourceEntryId!, range: clipped };
}

const EDITABLE = 'input, textarea, [contenteditable]';
const elementOf = (node: Node) => (node instanceof Element ? node : node.parentElement);

function touchesMarkdown(range: Range): boolean {
	if (elementOf(range.startContainer)?.closest('.markdown')) return true;
	if (elementOf(range.endContainer)?.closest('.markdown')) return true;
	const common = elementOf(range.commonAncestorContainer);
	return Boolean(
		common && [...common.querySelectorAll('.markdown')].some((el) => range.intersectsNode(el))
	);
}

function onlyInside(range: Range, selector: string): Element | null {
	const start = elementOf(range.startContainer)?.closest(selector);
	if (!start) return null;
	if (start.contains(range.endContainer)) return start;
	const spill = range.cloneRange();
	spill.setStartAfter(start);
	return selectedText(spill) ? null : start;
}

/** Write reconstructed Markdown to the clipboard when copying rendered Markdown (plain code inside
 * one `<pre>`, cell Markdown inside one table cell). */
export function copyMarkdownSelection(event: ClipboardEvent): void {
	if (event.defaultPrevented || !event.clipboardData) return;
	if (event.target instanceof Element && event.target.closest(EDITABLE)) return;
	const selection = window.getSelection();
	if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
	const range = selection.getRangeAt(0);
	if (
		elementOf(range.startContainer)?.closest(EDITABLE) ||
		elementOf(range.endContainer)?.closest(EDITABLE) ||
		!touchesMarkdown(range)
	)
		return;
	const pre = onlyInside(range, 'pre');
	const cell = pre ? null : onlyInside(range, 'td, th');
	const text = pre
		? codeText(pre, range)
		: cell
			? children(cell, range).trim()
			: selectedText(range);
	if (!text) return;
	event.clipboardData.setData('text/plain', text);
	event.preventDefault();
}
