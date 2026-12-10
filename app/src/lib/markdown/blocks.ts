import { registerCacheCleanup } from '#lib/layout/idle-cleanup.js';
import { Lexer } from 'marked';
import { memoized } from './lru';

// Port of streamdown 2.5.0 parseMarkdownIntoBlocks; see streamdown-LICENSE.
const voidTags = [
	'area',
	'base',
	'br',
	'col',
	'embed',
	'hr',
	'img',
	'input',
	'link',
	'meta',
	'param',
	'source',
	'track',
	'wbr'
];
function openingCount(source: string, tag: string): number {
	if (voidTags.includes(tag.toLowerCase())) return 0;
	return (source.match(new RegExp(`<${tag}(?=[\\s>/])[^>]*>`, 'gi')) ?? []).filter(
		(value) => !value.trimEnd().endsWith('/>')
	).length;
}
function closingCount(source: string, tag: string): number {
	return source.match(new RegExp(`</${tag}(?=[\\s>])[^>]*>`, 'gi'))?.length ?? 0;
}
const hasFootnotes = (markdown: string) =>
	/\[\^[\w-]{1,200}\](?!:)/.test(markdown) || /\[\^[\w-]{1,200}\]:/.test(markdown);

interface Block {
	raw: string;
	/** The `marked` type of the block's first token; a merged HTML or math tail keeps it. */
	type: string;
}

function lexIntoBlocks(markdown: string): Block[] {
	const blocks: Block[] = [];
	const openTags: string[] = [];
	let lastWasCode = false;
	for (const token of Lexer.lex(markdown, { gfm: true })) {
		const raw = token.raw;
		const last = blocks.length - 1;
		if (openTags.length) {
			blocks[last].raw += raw;
			const tag = openTags.at(-1)!;
			for (let i = 0; i < openingCount(raw, tag); i++) openTags.push(tag);
			for (let i = 0; i < closingCount(raw, tag); i++) if (openTags.at(-1) === tag) openTags.pop();
			continue;
		}
		if (token.type === 'html' && token.block) {
			const tag = raw.match(/<(\w+)[\s>]/)?.[1];
			if (tag && openingCount(raw, tag) > closingCount(raw, tag)) openTags.push(tag);
		}
		if (last >= 0 && !lastWasCode && (blocks[last].raw.match(/\$\$/g)?.length ?? 0) % 2 === 1) {
			blocks[last].raw += raw;
			continue;
		}
		blocks.push({ raw, type: token.type });
		if (token.type !== 'space') lastWasCode = token.type === 'code';
	}
	return blocks;
}

const rawOf = (blocks: Block[]) => blocks.map((block) => block.raw);

function parseBlocks(markdown: string): Block[] {
	return hasFootnotes(markdown) ? [{ raw: markdown, type: 'footnotes' }] : lexIntoBlocks(markdown);
}
const parseSettledBlocks = memoized(parseBlocks, 512);

registerCacheCleanup((evictCaches) => {
	if (evictCaches) parseSettledBlocks.clear();
});

export function parseMarkdownIntoBlocks(markdown: string): string[] {
	return rawOf(parseBlocks(markdown));
}

const endsAtBlankLine = (block: string) => block.trim() === '' || /\n[ \t]*\n$/.test(block);
const reopensAfterBlankLine = (type: string) => type === 'list' || type === 'blockquote';

/** Splits growing Markdown, freezing only blocks that end at a blank line before the active one. */
export class BlockSplitter {
	#blocks: Block[] = [];

	/** A settled (non-streaming) split is always the canonical full parse. */
	split(markdown: string, streaming = true): string[] {
		if (!streaming || hasFootnotes(markdown)) {
			this.#blocks = streaming ? parseBlocks(markdown) : parseSettledBlocks(markdown);
			return rawOf(this.#blocks);
		}
		const settled = this.#settledPrefix(markdown);
		const offset = settled.reduce((total, block) => total + block.raw.length, 0);
		this.#blocks = [...settled, ...lexIntoBlocks(markdown.slice(offset))];
		return rawOf(this.#blocks);
	}

	/** A list or blockquote may continue after a blank line, so only the block after it can freeze it. */
	#settledPrefix(markdown: string): Block[] {
		const boundary = this.#blocks.findLastIndex(
			(block, index) =>
				index < this.#blocks.length - 1 &&
				endsAtBlankLine(block.raw) &&
				!reopensAfterBlankLine(this.#lastContentType(index))
		);
		const settled = this.#blocks.slice(0, boundary + 1);
		let offset = 0;
		for (const block of settled) {
			if (!markdown.startsWith(block.raw, offset)) return [];
			offset += block.raw.length;
		}
		return settled;
	}

	#lastContentType(index: number): string {
		return this.#blocks.slice(0, index + 1).findLast((block) => block.type !== 'space')?.type ?? '';
	}
}
