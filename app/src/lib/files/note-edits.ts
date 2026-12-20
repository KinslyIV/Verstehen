import { editorViewCtx, parserCtx, serializerCtx } from '@milkdown/kit/core';
import type { Ctx } from '@milkdown/kit/ctx';
import { closeHistory } from '@milkdown/kit/prose/history';
import { Fragment, Slice, type Node, type ResolvedPos } from '@milkdown/kit/prose/model';
import { TextSelection, type Selection, type Transaction } from '@milkdown/kit/prose/state';
import { transformMathDelimiters } from '#lib/markdown/math-delims.js';

/** The note as it was when an AI edit started, and the range the edit replaces. */
export interface NoteSelection {
	before: string;
	selection: string;
	after: string;
	/** The whole range is inside one code or math block, so text goes in and out raw. */
	inCode: boolean;
	language: string;
	from: number;
	to: number;
	doc: Node;
}

export const isRemoteSrc = (src: string) =>
	/^[a-z][a-z0-9+.-]*:/i.test(src) || src.startsWith('//');

/** The Markdown that shows raw block source the way its code or math block does. */
export function blockMarkdown(language: string, source: string): string {
	if (language.toLowerCase() === 'latex') return `$$\n${source}\n$$`;
	return `\`\`\`\`${language}\n${source}\n\`\`\`\``;
}

/** Mark the range while the note is serialized once. Punctuation, because the serializer encodes
 * letters that touch `**` or `_`, and doubled, so a note's own character is not taken for one.
 */
const RANGE_START = '⸠⸠';
const RANGE_END = '⸡⸡';

const withinOneTextblock = ($from: ResolvedPos, $to: ResolvedPos) =>
	$from.sameParent($to) && $from.parent.inlineContent;

/** The depth of the table around a position, or 0. */
function tableDepth($pos: ResolvedPos): number {
	let depth = $pos.depth;
	while (depth > 0 && $pos.node(depth).type.name !== 'table') depth--;
	return depth;
}

/** A selection across blocks covers those blocks whole, and a table or container it fills. */
function editRange({ $from, $to, from, to }: Selection): [number, number] {
	if (from === to || withinOneTextblock($from, $to)) return [from, to];
	const range = $from.blockRange($to)!;
	let { start, end, depth } = range;
	const table = tableDepth($from);
	if (table > 0 && table <= depth) {
		[start, end, depth] = [$from.before(table), $from.after(table), table - 1];
	}
	while (depth > 0 && start === $from.start(depth) && end === $from.end(depth)) {
		[start, end, depth] = [$from.before(depth), $from.after(depth), depth - 1];
	}
	return [start, end];
}

/** The range as Markdown of its own; list items keep the list around them. */
function rangeMarkdown(doc: Node, from: number, to: number, serialize: (doc: Node) => string) {
	if (from === to) return '';
	const $from = doc.resolve(from);
	const { parent } = $from;
	if (parent.type.spec.code) return doc.textBetween(from, to);
	const content = parent.content.cut($from.parentOffset, $from.parentOffset + to - from);
	const { schema } = doc.type;
	if (parent.inlineContent) {
		const mark = (text: string) => Fragment.from(schema.text(text));
		const marked = mark(RANGE_START).append(content).append(mark(RANGE_END));
		return serialize(doc.type.create(null, schema.nodes.paragraph.create(null, marked)))
			.trimEnd()
			.slice(RANGE_START.length, -RANGE_END.length);
	}
	const blocks = doc.type.validContent(content) ? content : parent.copy(content);
	return serialize(doc.type.create(null, blocks)).trimEnd();
}

/** Marks shared by the content on both sides of `pos` (inside bold, italic or a link). */
function sharedMarks($pos: ResolvedPos) {
	const { nodeBefore, nodeAfter } = $pos;
	return nodeBefore?.marks.filter((mark) => nodeAfter && mark.isInSet(nodeAfter.marks)) ?? [];
}

/** Puts a range marker at `pos`, outside any bold, italic or link that starts or ends there. */
function insertMarker(tr: Transaction, pos: number, marker: string) {
	const marks = sharedMarks(tr.doc.resolve(pos));
	return tr.replaceRangeWith(pos, pos, tr.doc.type.schema.text(marker, marks));
}

/** Applies marks shared by both sides of an empty cursor so inline inserts don't split them. */
function withSharedMarks(fragment: Fragment, $pos: ResolvedPos): Fragment {
	const marks = sharedMarks($pos);
	if (!marks.length) return fragment;
	const nodes: Node[] = [];
	fragment.forEach((node) => {
		let next = node.marks;
		for (const mark of marks) {
			if (mark.type.spec.code && !node.isText) continue;
			if (
				!next.some((existing) => existing.type === mark.type || existing.type.excludes(mark.type))
			) {
				next = mark.addToSet(next);
			}
		}
		nodes.push(next === node.marks ? node : node.mark(next));
	});
	return Fragment.fromArray(nodes);
}

export function captureNoteSelection(ctx: Ctx): NoteSelection {
	const { state } = ctx.get(editorViewCtx);
	const serialize = ctx.get(serializerCtx);
	const [from, to] = editRange(state.selection);
	const marked = insertMarker(insertMarker(state.tr, to, RANGE_END), from, RANGE_START).doc;
	const [before, rest = ''] = serialize(marked).split(RANGE_START);
	const { parent } = state.doc.resolve(from);
	const inCode = !!parent.type.spec.code;
	return {
		before,
		selection: rangeMarkdown(state.doc, from, to, serialize),
		after: rest.split(RANGE_END)[1] ?? '',
		inCode,
		language: inCode ? String(parent.attrs.language ?? '') : '',
		from,
		to,
		doc: state.doc
	};
}

/** Raw text with the edge newlines of the text it replaces, so the lines around it stay apart. */
function withEdgeNewlines(text: string, replaced: string): string {
	const start = /^\n*/.exec(replaced)![0];
	const end = /\n*$/.exec(replaced.slice(start.length))![0];
	return start + text.replace(/^\n+|\n+$/g, '') + end;
}

/** A single paragraph's content with the edge spaces of `spaced`, which Markdown drops; else null. */
function inlineContent(parsed: Node, spaced: string): Fragment | null {
	const paragraph = parsed.firstChild;
	if (parsed.childCount !== 1 || paragraph?.type.name !== 'paragraph') return null;
	const { schema } = parsed.type;
	const space = (text: string) => (text ? Fragment.from(schema.text(text)) : Fragment.empty);
	return space(/^[ \t]*/.exec(spaced)![0])
		.append(paragraph.content)
		.append(space(/[ \t]*$/.exec(spaced.trimStart())![0]));
}

/** The items of a result that is one list like `list`, so they can join it. */
function listItems(parsed: Node, list: Node | undefined): Fragment | null {
	const only = parsed.childCount === 1 ? parsed.firstChild : null;
	return only && only.type === list?.type && /_list$/.test(only.type.name) ? only.content : null;
}

/** Replaces text inside one paragraph, heading, or cell with blocks. */
function replaceTextWithBlocks(tr: Transaction, from: number, to: number, parsed: Node) {
	const $from = tr.doc.resolve(from);
	const item = $from.depth - 1;
	const items = item > 0 ? listItems(parsed, $from.node(item - 1)) : null;
	const whole = from === $from.start() && to === $from.end() && $from.node(item).childCount === 1;
	if (items && whole) return tr.replaceWith($from.before(item), $from.after(item), items);
	if (items && from === to) return tr.insert($from.after(item), items);
	const text = (start: number, end: number) => tr.doc.textBetween(start, end, '', '￼');
	const spacesBefore = / *$/.exec(text($from.start(), from))![0].length;
	const spacesAfter = /^ */.exec(text(to, $from.end()))![0].length;
	return tr.replaceRange(from - spacesBefore, to + spacesAfter, new Slice(parsed.content, 0, 0));
}

/** Replaces whole blocks; anything but items splits the list that held the replaced items. */
function replaceBlocks(tr: Transaction, from: number, to: number, parsed: Node) {
	const $from = tr.doc.resolve(from);
	const { parent } = $from;
	const content = listItems(parsed, parent);
	if (content || !/_list$/.test(parent.type.name))
		return tr.replaceWith(from, to, content ?? parsed.content);
	const start = $from.parentOffset;
	const rest = [parent.content.cut(0, start), parent.content.cut(start + to - from)];
	const [head, tail] = rest.map((items) => (items.size ? [parent.copy(items)] : []));
	return tr.replaceWith($from.before(), $from.after(), [...head, ...parsed.children, ...tail]);
}

/** Replaces the captured range in one undo step; false when the note changed since the capture. */
export function applyNoteEdit(ctx: Ctx, target: NoteSelection, text: string): boolean {
	const view = ctx.get(editorViewCtx);
	const { state } = view;
	const { doc, from, to } = target;
	if (!state.doc.eq(doc)) return false;
	const tr = closeHistory(state.tr);
	const $from = doc.resolve(from);
	if (target.inCode) {
		const replaced = doc.textBetween(from, to);
		tr.insertText(from === to ? text : withEdgeNewlines(text, replaced), from, to);
	} else {
		const inCell = tableDepth($from) > 0;
		const transformed = transformMathDelimiters(text);
		const markdown = inCell
			? transformed.replace(/^\n+|\n+$/g, '').replace(/\s*\n\s*/g, ' ')
			: transformed;
		const parsed = ctx.get(parserCtx)(markdown);
		const spaced = from === to ? markdown : doc.textBetween(from, to, '', '￼');
		const inline = $from.parent.inlineContent ? inlineContent(parsed, spaced) : null;
		if (inline) tr.replaceWith(from, to, from === to ? withSharedMarks(inline, $from) : inline);
		else if (inCell) tr.insertText(markdown, from, to);
		else if ($from.parent.inlineContent) replaceTextWithBlocks(tr, from, to, parsed);
		else replaceBlocks(tr, from, to, parsed);
	}
	const end = TextSelection.near(tr.doc.resolve(tr.mapping.map(to)), -1);
	view.dispatch(tr.setSelection(end).scrollIntoView());
	view.focus();
	return true;
}

/** Inserts an image block at the cursor, or at the note's end; never inside a table or code. */
export function insertNoteImage(ctx: Ctx, src: string, atCursor: boolean): void {
	const view = ctx.get(editorViewCtx);
	const { tr, selection, schema } = view.state;
	const { $to } = selection;
	const table = tableDepth($to);
	const image = schema.nodes['image-block'].create({ src });
	let from = atCursor ? $to.pos : tr.doc.content.size;
	let to = from;
	if (!atCursor) {
		const last = tr.doc.lastChild;
		if (last?.type === schema.nodes.paragraph && last.content.size === 0)
			from = tr.doc.content.size - last.nodeSize;
	} else if (table > 0) {
		from = to = $to.after(table);
	} else if ($to.parent.type.spec.code) {
		from = to = $to.after();
	}
	tr.replaceRangeWith(from, to, image);
	let end = tr.mapping.map(to);
	tr.mapping.maps.at(-1)!.forEach((_from, _to, _newFrom, newTo) => (end = newTo));
	const $end = tr.doc.resolve(end);
	if ($end.depth === 0 && !$end.nodeAfter) tr.insert(end, schema.nodes.paragraph.create());
	view.dispatch(tr.setSelection(TextSelection.near(tr.doc.resolve(end))).scrollIntoView());
}
