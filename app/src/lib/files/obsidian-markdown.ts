import type { Crepe } from '@milkdown/crepe';
import { imageBlockSchema } from '@milkdown/kit/component/image-block';
import { remarkStringifyOptionsCtx } from '@milkdown/kit/core';
import { remarkPreserveEmptyLinePlugin } from '@milkdown/kit/preset/commonmark';
import type { Node } from '@milkdown/kit/prose/model';
import { Plugin, PluginKey } from '@milkdown/kit/prose/state';
import { Decoration, DecorationSet } from '@milkdown/kit/prose/view';
import { $prose } from '@milkdown/kit/utils';

/** Drops the escapes that stop Obsidian reading wikilinks, embeds and tags in serialized text. */
export function unescapeObsidian(markdown: string): string {
	return markdown
		.replace(
			/\\\[\\\[((?:(?!\]\]).)+)\]\](?!\()/g,
			(_match, target: string) => `[[${target.replace(/\\([^\w\s|])/g, '$1')}]]`
		)
		.replace(/(^|\n)\\#(?=[^\s#])/g, '$1#');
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

/** Styles one quote as a callout box: the marker becomes a label, the rest of its line a title. */
function calloutDecorations(quote: Node, pos: number): Decoration[] {
	const paragraph = quote.firstChild;
	if (paragraph?.type.name !== 'paragraph') return [];
	const text = paragraph.textBetween(0, paragraph.content.size, '\n', '\ufffc');
	const marker = CALLOUT_MARKER.exec(text);
	if (!marker) return [];
	const type = marker[1].trim().toLowerCase();
	const start = pos + 2;
	const lineEnd = text.indexOf('\n');
	const titleEnd = lineEnd === -1 ? text.length : lineEnd;
	const decorations = [
		Decoration.node(pos, pos + quote.nodeSize, {
			class: 'note-callout',
			'data-callout-color': CALLOUT_COLORS[type] ?? 'blue'
		}),
		Decoration.inline(start, start + marker[0].length, { class: 'note-callout-marker' }),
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

function decorateCallouts(doc: Node): DecorationSet {
	const decorations: Decoration[] = [];
	doc.descendants((node, pos) => {
		if (node.type.name === 'blockquote') decorations.push(...calloutDecorations(node, pos));
		return !node.isTextblock;
	});
	return DecorationSet.create(doc, decorations);
}

const calloutPlugin = $prose(() => {
	const key = new PluginKey<DecorationSet>('note-callouts');
	return new Plugin<DecorationSet>({
		key,
		state: {
			init: (_config, state) => decorateCallouts(state.doc),
			apply: (tr, decorations) => (tr.docChanged ? decorateCallouts(tr.doc) : decorations)
		},
		props: { decorations: (state) => key.getState(state) }
	});
});

/** Makes a new Crepe editor write Markdown Obsidian can read, and show its callouts as boxes. */
export async function useObsidianMarkdown({ editor }: Crepe): Promise<void> {
	await editor.remove(remarkPreserveEmptyLinePlugin);
	editor.use(imageSchema).use(calloutPlugin);
	editor.config((ctx) =>
		ctx.update(remarkStringifyOptionsCtx, (options) => {
			const base = options.handlers?.text;
			return {
				...options,
				handlers: {
					...options.handlers,
					text: (node, parent, state, info) => {
						const escaped = base
							? base(node, parent, state, info)
							: state.safe(node.value as string, info);
						const text = unescapeObsidian(escaped);
						const startsQuote = state.stack.at(-3) === 'blockquote' && parent?.children[0] === node;
						return startsQuote ? text.replace(/^\\\[!/, '[!') : text;
					}
				}
			};
		})
	);
}
