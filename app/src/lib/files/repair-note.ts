import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import remarkParse from 'remark-parse';
import { unified } from 'unified';
import { visit } from 'unist-util-visit';

/** A byte order mark, which the parser leaves out of its offsets, then the note's properties. */
const HEAD = /^\uFEFF?(?:---\r?\n(?:[^]*?\r?\n)?---[ \t]*(?:\r?\n|$))?/;
const PLACEHOLDER = '<br />';
const NOTE_IMAGE = /^!\[([^\]]*)\]\(([^()\s]*\.assets\/\d{8}-\d{6}-[0-9a-f]{6}-[^()\s]*)/;

const processor = unified().use(remarkParse).use(remarkGfm).use(remarkMath);

/** Fixes what earlier versions saved and Obsidian misreads: `<br />` lines and image links. */
export function repairNote(markdown: string): string {
	const head = HEAD.exec(markdown)![0];
	const body = markdown.slice(head.length);
	if (!body.includes(PLACEHOLDER) && !body.includes('.assets/')) return markdown;
	const edits: { start: number; end: number; text: string }[] = [];
	visit(processor.parse(body), (node, index, parent) => {
		const start = node.position?.start.offset;
		let end = node.position?.end.offset;
		if (start === undefined || end === undefined) return;
		if (node.type === 'image') {
			const source = body.slice(start, end);
			edits.push({ start, end, text: source.replace(NOTE_IMAGE, repairImage) });
		} else if (node.type === 'html' && node.value === PLACEHOLDER) {
			const emptyCell = parent?.type === 'tableCell' && parent.children.length === 1;
			if (parent?.type === 'root') end += /^(?:[ \t]*\r?\n){0,2}/.exec(body.slice(end))![0].length;
			else if (parent?.type === 'listItem') {
				if (index === 0 && parent.children.length > 1) return;
			} else if (!emptyCell && parent?.type !== 'blockquote') return;
			edits.push({ start, end, text: '' });
		}
	});
	let repaired = body;
	for (const { start, end, text } of edits.reverse()) {
		const before = repaired.slice(0, start);
		const atLineEnd = !text && /^(?:\r?\n|$)/.test(repaired.slice(end));
		repaired = (atLineEnd ? before.replace(/[ \t]+$/, '') : before) + text + repaired.slice(end);
	}
	return head + repaired;
}

/** Keeps a resized image's ratio, drops the default one, and frees what Obsidian won't decode. */
function repairImage(_match: string, alt: string, src: string): string {
	const decoded = src.replace(/%(?:2C|3B|40|26|3D|2B|24)/gi, decodeURIComponent);
	const path = decoded.split('$').length > 2 ? decoded.replaceAll('$', '\\$') : decoded;
	return `![${alt === '1.00' ? '' : alt}](${path}`;
}
