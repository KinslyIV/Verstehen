const BLOCKS = 'p, li, h1, h2, h3, h4, h5, h6, pre, tr, blockquote, div, .code-line';

/** The selected text with formulas as their TeX source, a newline after each block, and no UI labels. */
export function selectedText(range: Range): string {
	const holder = document.createElement('div');
	holder.append(range.cloneContents());
	for (const label of holder.querySelectorAll('.select-none')) label.remove();
	for (const formula of holder.querySelectorAll('.katex')) {
		const tex = formula.querySelector('annotation[encoding="application/x-tex"]')?.textContent;
		const display = formula.closest('.katex-display');
		formula.replaceWith(tex ? (display ? `$$${tex}$$` : `$${tex}$`) : '');
	}
	holder.querySelectorAll('.katex-display').forEach((display) => display.append('\n'));
	holder.querySelectorAll(BLOCKS).forEach((block) => block.append('\n'));
	return (holder.textContent ?? '').replace(/\n{2,}/g, '\n').trim();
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
