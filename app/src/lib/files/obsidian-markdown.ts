import type { Crepe } from '@milkdown/crepe';
import { imageBlockSchema } from '@milkdown/kit/component/image-block';
import { remarkStringifyOptionsCtx } from '@milkdown/kit/core';
import type { Node } from '@milkdown/kit/prose/model';
import { Plugin, PluginKey, type EditorState } from '@milkdown/kit/prose/state';
import { Decoration, DecorationSet } from '@milkdown/kit/prose/view';
import { $prose } from '@milkdown/kit/utils';
import type { Html, Image, Paragraph } from 'mdast';
import { gfmTaskListItemToMarkdown } from 'mdast-util-gfm-task-list-item';
import { defaultHandlers, type Handle } from 'mdast-util-to-markdown';

/** Drops the escapes that stop Obsidian reading wikilinks, embeds and tags in serialized text. */
export function unescapeObsidian(markdown: string): string {
	return markdown
		.replace(
			/\\\[\\\[((?:(?!\]\]).)+)\]\](?!\()/g,
			(_match, target: string) => `[[${target.replace(/\\([^A-Za-z0-9\s|])/g, '$1')}]]`
		)
		.replace(
			/(^|\s)\\?#((?:[\p{L}\p{M}\p{N}/-]|\\?_)+)/gu,
			(_match, before: string, tag: string) => `${before}#${tag.replaceAll('\\_', '_')}`
		);
}

/** Images at their normal size keep their description instead of Crepe's `1.00` ratio. */
const imageSchema = imageBlockSchema.extendSchema((base) => (ctx) => {
	const schema = base(ctx);
	return {
		...schema,
		toMarkdown: {
			...schema.toMarkdown,
			runner: (state, node) => {
				const resized = Number(node.attrs.ratio).toFixed(2) !== '1.00';
				const alt = node.attrs.alt || (resized ? null : '');
				schema.toMarkdown.runner(state, node.type.create({ ...node.attrs, alt }));
			}
		}
	};
});

const CALLOUT_MARKER = /^\[!([^\]\n]+)\][+-]?[ \t]*/;

const CALLOUT_COLORS: Record<string, string> = {
	abstract: 'cyan',
	summary: 'cyan',
	tldr: 'cyan',
	tip: 'cyan',
	hint: 'cyan',
	important: 'cyan',
	success: 'green',
	check: 'green',
	done: 'green',
	question: 'orange',
	help: 'orange',
	faq: 'orange',
	warning: 'orange',
	caution: 'orange',
	attention: 'orange',
	failure: 'red',
	fail: 'red',
	missing: 'red',
	danger: 'red',
	error: 'red',
	bug: 'red',
	example: 'purple',
	quote: 'gray',
	cite: 'gray'
};

/** Styles one quote as a callout box titled like Obsidian; `active` shows its raw marker. */
function calloutDecorations(quote: Node, pos: number, active: boolean): Decoration[] {
	const paragraph = quote.firstChild;
	if (paragraph?.type.name !== 'paragraph') return [];
	const text = paragraph.textBetween(0, paragraph.content.size, '\n', (leaf) =>
		leaf.type.name === 'hardbreak' ? '\n' : '\ufffc'
	);
	const marker = CALLOUT_MARKER.exec(text);
	if (!marker) return [];
	const type = marker[1].trim().toLowerCase();
	const start = pos + 2;
	const lineEnd = text.indexOf('\n');
	const titleEnd = lineEnd === -1 ? text.length : lineEnd;
	const untitled = !text.slice(marker[0].length, titleEnd).trim();
	const decorations = [
		Decoration.node(pos, pos + quote.nodeSize, {
			class: active ? 'note-callout note-callout-active' : 'note-callout',
			'data-callout-color': CALLOUT_COLORS[type] ?? 'blue'
		}),
		Decoration.inline(start, start + marker[0].length, {
			class: 'note-callout-marker',
			'data-label': untitled ? type.charAt(0).toUpperCase() + type.slice(1) : ''
		}),
		Decoration.inline(start + marker[0].length, start + titleEnd, { class: 'note-callout-title' })
	];
	paragraph.forEach((node, offset) => {
		if (node.type.name === 'hardbreak' && node.attrs.isInline)
			decorations.push(
				Decoration.node(start + offset, start + offset + node.nodeSize, {
					class: 'note-callout-break'
				})
			);
	});
	return decorations;
}

function decorateCallouts({ doc, selection: { from, to } }: EditorState): DecorationSet {
	const decorations: Decoration[] = [];
	doc.descendants((node, pos) => {
		if (node.type.name === 'blockquote') {
			const active = from > pos && to < pos + node.nodeSize;
			decorations.push(...calloutDecorations(node, pos, active));
		}
		return !node.isTextblock;
	});
	return DecorationSet.create(doc, decorations);
}

const calloutPlugin = $prose(() => {
	const key = new PluginKey<DecorationSet>('note-callouts');
	return new Plugin<DecorationSet>({
		key,
		state: {
			init: (_config, state) => decorateCallouts(state),
			apply: (tr, decorations, _old, state) =>
				tr.docChanged || tr.selectionSet ? decorateCallouts(state) : decorations
		},
		props: { decorations: (state) => key.getState(state) }
	});
});

/** GFM's paragraph handler, which writes the checkbox of a task. */
const gfmParagraph = gfmTaskListItemToMarkdown().handlers!.paragraph!;

/** An empty line writes nothing, unless it holds a task's checkbox or a bullet's nested blocks. */
const paragraph: Handle = (node: Paragraph, parent, state, info) => {
	const [only] = node.children;
	const isEmptyLine = node.children.length === 1 && only.type === 'html' && only.value === '<br />';
	const holdsItem =
		parent?.type === 'listItem' &&
		parent.children[0] === node &&
		(typeof parent.checked === 'boolean' || parent.children.length > 1);
	return isEmptyLine && !holdsItem ? '' : gfmParagraph(node, parent, state, info);
};

const tableCellHtml: Handle = (node: Html, parent) =>
	parent?.type === 'tableCell' && parent.children.length === 1 && node.value === '<br />'
		? ''
		: defaultHandlers.html(node);

/** Leaves `&` and a lone `$` bare in images: Obsidian may not unescape them, and two `$` are math. */
const image: Handle = (node: Image, parent, state, info) => {
	const written = defaultHandlers.image(node, parent, state, info).replace(/\\&(?![#\w]+;)/g, '&');
	return written.split('$').length === 2 ? written.replace('\\$', '$') : written;
};

/** Makes a new Crepe editor write Markdown Obsidian can read, and show its callouts as boxes. */
export function useObsidianMarkdown({ editor }: Crepe): void {
	editor.use(imageSchema).use(calloutPlugin);
	editor.config((ctx) =>
		ctx.update(remarkStringifyOptionsCtx, (options) => {
			const base = options.handlers?.text ?? defaultHandlers.text;
			const text: Handle = (node, parent, state, info) => {
				const written = unescapeObsidian(base(node, parent, state, info));
				const startsQuote = state.stack.at(-3) === 'blockquote' && parent?.children[0] === node;
				return startsQuote ? written.replace(/^\\\[!/, '[!') : written;
			};
			return {
				...options,
				handlers: {
					...options.handlers,
					text,
					paragraph,
					html: Object.assign(tableCellHtml, { peek: defaultHandlers.html.peek }),
					image: Object.assign(image, { peek: defaultHandlers.image.peek })
				}
			};
		})
	);
}
