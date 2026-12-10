import { registerCacheCleanup } from '#lib/layout/idle-cleanup.js';
import { readContentSpans } from './content-reader';
import { memoized } from './lru';
const escaped = (text: string, i: number) => {
	let n = 0;
	while (i > 0 && text[--i] === '\\') n++;
	return n % 2 === 1;
};

function indented(text: string, i: number): boolean {
	const prefix = text.slice(text.lastIndexOf('\n', i - 1) + 1, i);
	return prefix.length > 0 && /^[ \t]+$/.test(prefix);
}
function blockPosition(text: string, i: number): boolean {
	return /^[ \t]*$/.test(text.slice(text.lastIndexOf('\n', i - 1) + 1, i));
}

function replaceEscapedDollars(content: string): string {
	let out = '';
	for (let i = 0; i < content.length; i++) {
		if (content[i] === '\\' && content[i + 1] === '$' && !escaped(content, i)) {
			out += '\\text{\\textdollar}';
			i++;
		} else out += content[i];
	}
	return out;
}

export function transformMathDelimiters(markdown: string): string {
	let offset = 0;
	return readContentSpans(markdown)
		.map((span) => {
			const start = offset;
			offset += span.raw.length;
			if (span.kind !== 'math') return span.raw;
			if (span.open === '$') return '$' + replaceEscapedDollars(span.body) + span.close;
			if (span.open !== '\\(' && span.open !== '\\[') return span.raw;
			const body = span.body.trim();
			if (!body) return span.raw;
			if (span.open === '\\(') return `$$${body}$$`;
			if (indented(markdown, start)) return `$$${body.replace(/\s*\n\s*/g, ' ')}$$`;
			const before = blockPosition(markdown, start) ? '' : '\n\n';
			const end = start + span.raw.length;
			const after = end === markdown.length || markdown[end] === '\n' ? '' : '\n\n';
			return `${before}$$\n${body}\n$$${after}`;
		})
		.join('');
}

const even = (count: number) => count % 2 === 0;

/** Whether converting `raw` alone gives the same text as converting it inside any longer Markdown. */
function convertsAlone(raw: string, converted: string): boolean {
	return (
		!converted.includes('\\[') &&
		even(converted.match(/\$\$/g)?.length ?? 0) &&
		even(raw.match(/`{3,}|~{3,}/g)?.length ?? 0) &&
		!/^[ \t]*</m.test(raw)
	);
}

/** Start of the last line that follows a blank line and opens a new top-level block, or 0. */
function lastBlockStart(text: string): number {
	const match = [...text.matchAll(/\n[ \t]*\n(?=[^\s<])/g)].at(-1);
	return match ? match.index + match[0].length : 0;
}

/** Converts growing Markdown like `transformMathDelimiters`, converting each finished block only once. */
export class StreamingMathDelimiters {
	#raw = '';
	#converted = '';
	#rejectedEnd = 0;

	transform(markdown: string): string {
		if (!markdown.startsWith(this.#raw)) this.#raw = this.#converted = '';
		const rest = markdown.slice(this.#raw.length);
		const cut = lastBlockStart(rest);
		if (cut > 0 && this.#raw.length + cut !== this.#rejectedEnd) {
			const finished = rest.slice(0, cut);
			const converted = transformMathDelimiters(finished);
			if (convertsAlone(finished, converted)) {
				this.#raw += finished;
				this.#converted += converted;
			} else this.#rejectedEnd = this.#raw.length + cut;
		}
		return this.#converted + transformMathDelimiters(markdown.slice(this.#raw.length));
	}
}

/** `transformMathDelimiters` for finished text, which reopened sessions convert again and again. */
export const transformSettledMathDelimiters = memoized(transformMathDelimiters, 512);

registerCacheCleanup((evictCaches) => {
	if (evictCaches) transformSettledMathDelimiters.clear();
});
