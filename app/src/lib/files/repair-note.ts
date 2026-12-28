import type { Nodes, Root } from 'mdast';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import remarkParse from 'remark-parse';
import { unified } from 'unified';
import { visit } from 'unist-util-visit';
import { isEmptyLine, needsEmptyLine } from './empty-lines.js';

/** A byte order mark, which the parser leaves out of its offsets, then the note's properties. */
const HEAD = /^\uFEFF?(?:---\r?\n(?:[^]*?\r?\n)?---[ \t]*(?:\r?\n|$))?/;
const NOTE_IMAGE = /^!\[([^\]]*)\]\(([^()\s]*\.assets\/\d{8}-\d{6}-[0-9a-f]{6}-[^()\s]*)/;

const processor = unified().use(remarkParse).use(remarkGfm).use(remarkMath);

interface Edit {
	start: number;
	end: number;
	text: string;
}

/** Fixes what earlier versions saved and Obsidian misreads: `<br />` lines and image links. */
export function repairNote(markdown: string): string {
	const head = HEAD.exec(markdown)![0];
	const body = markdown.slice(head.length);
	if (!body.includes('<br />') && !body.includes('.assets/')) return markdown;
	const linked = applyEdits(body, imageEdits(body, processor.parse(body)));
	const tree = processor.parse(linked);
	const cleaned = applyEdits(linked, emptyLineEdits(linked, tree));
	const same = structure(processor.parse(cleaned)) === structure(tree);
	return head + (same ? cleaned : linked);
}

function imageEdits(body: string, tree: Root): Edit[] {
	const edits: Edit[] = [];
	visit(tree, 'image', ({ position }) => {
		const start = position!.start.offset!;
		const end = position!.end.offset!;
		edits.push({ start, end, text: body.slice(start, end).replace(NOTE_IMAGE, repairImage) });
	});
	return edits;
}

function emptyLineEdits(body: string, tree: Root): Edit[] {
	const edits: Edit[] = [];
	visit(tree, 'html', (node, _index, parent) => {
		if (!parent || !isEmptyLine(node) || needsEmptyLine(node, parent)) return;
		if (parent.type === 'paragraph' || (parent.type === 'tableCell' && parent.children.length > 1))
			return;
		const start = node.position!.start.offset!;
		const end = node.position!.end.offset!;
		const blank = parent.type === 'root' ? /^(?:[ \t]*\r?\n){0,2}/.exec(body.slice(end))![0] : '';
		edits.push({ start, end: end + blank.length, text: '' });
	});
	return edits;
}

function applyEdits(body: string, edits: Edit[]): string {
	return edits.reduceRight((text, edit) => {
		const before = text.slice(0, edit.start);
		const after = text.slice(edit.end);
		const endsLine = !edit.text && /^(?:\r?\n|$)/.test(after);
		return (endsLine ? before.replace(/[ \t]+$/, '') : before) + edit.text + after;
	}, body);
}

/** The note's blocks and text without empty lines; bullet lists they kept apart count as one. */
function structure(tree: Root): string {
	const shape = (node: Nodes): unknown => {
		if (!('children' in node)) return { ...node, position: undefined };
		const children: Nodes[] = [];
		for (const child of node.children.filter((child) => !isEmptyLine(child))) {
			const last = children.at(-1);
			if (child.type === 'list' && last?.type === 'list' && !child.ordered && !last.ordered)
				children[children.length - 1] = {
					...last,
					children: [...last.children, ...child.children]
				};
			else children.push(child);
		}
		return { ...node, position: undefined, spread: undefined, children: children.map(shape) };
	};
	return JSON.stringify(shape(tree));
}

/** Keeps a resized image's ratio, drops the default one, and frees what Obsidian won't decode. */
function repairImage(_match: string, alt: string, src: string): string {
	const decoded = src
		.replace(/%(?:2C|3B|40|26|3D|2B|24)/gi, decodeURIComponent)
		.replaceAll('\\$', '$');
	const path = decoded.split('$').length > 2 ? decoded.replaceAll('$', '\\$') : decoded;
	return `![${alt === '1.00' ? '' : alt}](${path}`;
}
