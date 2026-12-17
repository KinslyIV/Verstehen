import { imageSchema, linkSchema } from '@milkdown/kit/preset/commonmark';
import { InputRule } from '@milkdown/kit/prose/inputrules';
import type { Node } from '@milkdown/kit/prose/model';
import { TextSelection, type EditorState } from '@milkdown/kit/prose/state';
import type { EditorView } from '@milkdown/kit/prose/view';
import { $inputRule } from '@milkdown/kit/utils';
import { fromMarkdown } from 'mdast-util-from-markdown';

export function blockAt(state: EditorState): 'code' | 'list' | 'text' {
	const { $from } = state.selection;
	if ($from.parent.type.spec.code) return 'code';
	for (let depth = $from.depth; depth > 0; depth--) {
		if ($from.node(depth).type.name === 'list_item') return 'list';
	}
	return 'text';
}

/** Turns a paragraph holding only an opening fence into a code block. */
export function openFence(view: EditorView): boolean {
	const { $from, empty } = view.state.selection;
	const fence = /^```([a-z]*)$/.exec($from.parent.textContent);
	if (!empty || $from.parent.type.name !== 'paragraph' || !fence) return false;
	const start = $from.start();
	const code = view.state.schema.nodes.code_block;
	const tr = view.state.tr.delete(start, $from.end());
	view.dispatch(tr.setBlockType(start, start, code, { language: fence[1] }));
	return true;
}

/** Leaves a code block whose last line is a closing fence, dropping the fence. */
export function closeFence(view: EditorView): boolean {
	const { $from, empty } = view.state.selection;
	const text = $from.parent.textContent;
	if (!empty || !/(^|\n)```$/.test(text) || $from.parentOffset !== text.length) return false;
	const tr = view.state.tr.delete($from.pos - 3 - (text.length > 3 ? 1 : 0), $from.pos);
	const after = tr.mapping.map($from.after());
	tr.insert(after, view.state.schema.nodes.paragraph.create());
	view.dispatch(tr.setSelection(TextSelection.create(tr.doc, after + 1)).scrollIntoView());
	return true;
}

/** Typing `[text](href)` turns it into a link, as the other marks do. */
export const linkInputRule = $inputRule(
	(ctx) =>
		new InputRule(/\[([^\]]+)\]\(([^)\s]+)\)$/, (state, [, text, href], start, end) => {
			const link = linkSchema.type(ctx).create({ href });
			return state.tr.replaceWith(start, end, state.schema.text(text, [link]));
		})
);

/** Keeps pasted Markdown images as text so the composer never fetches remote image URLs. */
export const inertImageSchema = imageSchema.extendSchema((prev) => (ctx) => {
	const base = prev(ctx);
	return {
		...base,
		parseDOM: [
			{
				tag: 'span.markdown-input-image[data-src]',
				getAttrs: (dom) =>
					dom instanceof HTMLElement
						? {
								src: dom.dataset.src ?? '',
								alt: dom.dataset.alt ?? '',
								title: dom.dataset.title ?? ''
							}
						: false
			},
			...(base.parseDOM ?? [])
		],
		toDOM: (node) => {
			const src = String(node.attrs.src ?? '');
			const alt = String(node.attrs.alt ?? '');
			const title = String(node.attrs.title ?? '');
			const label = title ? `![${alt}](${src} "${title}")` : `![${alt}](${src})`;
			return [
				'span',
				{
					class: 'markdown-input-image',
					'data-src': src,
					'data-alt': alt,
					'data-title': title
				},
				label
			];
		}
	};
});

/** True when the document has only blank paragraphs/breaks (avoids serializing `<br />`). */
export function isBlankDoc(doc: Node): boolean {
	let blank = true;
	doc.descendants((node) => {
		if (!blank) return false;
		if (node.isText) {
			if (node.text?.trim()) blank = false;
		} else if (node.type.name !== 'paragraph' && node.type.name !== 'hardbreak') {
			blank = false;
		}
	});
	return blank;
}

/** Doubles single backslashes before `()[]` in prose text nodes so Remark keeps LaTeX delimiters. */
export function preserveMathDelimiters(markdown: string): string {
	if (!/\\[()[\]]/.test(markdown)) return markdown;
	const ranges: [number, number][] = [];
	const walk = (node: {
		type: string;
		position?: { start: { offset?: number }; end: { offset?: number } };
		children?: unknown[];
	}) => {
		if (node.type === 'text') {
			const start = node.position?.start.offset;
			const end = node.position?.end.offset;
			if (start !== undefined && end !== undefined) ranges.push([start, end]);
		} else if (Array.isArray(node.children)) {
			for (const child of node.children) walk(child as typeof node);
		}
	};
	walk(fromMarkdown(markdown));
	let out = '';
	let cursor = 0;
	for (const [start, end] of ranges) {
		if (start < cursor) continue;
		out += markdown.slice(cursor, start);
		out += markdown.slice(start, end).replace(/(?<!\\)\\([()[\]])/g, '\\\\$1');
		cursor = end;
	}
	return out + markdown.slice(cursor);
}
