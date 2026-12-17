import { linkSchema } from '@milkdown/kit/preset/commonmark';
import { InputRule } from '@milkdown/kit/prose/inputrules';
import { TextSelection, type EditorState } from '@milkdown/kit/prose/state';
import type { EditorView } from '@milkdown/kit/prose/view';
import { $inputRule } from '@milkdown/kit/utils';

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
