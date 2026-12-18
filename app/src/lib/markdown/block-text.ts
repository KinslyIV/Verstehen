import type { Element, ElementContent, RootContent } from 'hast';

export function texSource(node: RootContent): string {
	if (node.type !== 'element') return '';
	if (node.tagName === 'annotation')
		return node.children.map((n) => (n.type === 'text' ? n.value : '')).join('');
	return node.children.map(texSource).join('');
}

function classList(node: Element): string[] {
	const raw: unknown = node.properties?.className;
	if (Array.isArray(raw)) return raw.map(String);
	return typeof raw === 'string' ? raw.split(/\s+/) : [];
}

export function inlineCode(text: string): string {
	const runs = text.match(/`+/g) ?? [];
	const fence = '`'.repeat(Math.max(0, ...runs.map((r) => r.length)) + 1);
	const pad = /^`|`$|^ .*[^ ].* $/s.test(text) ? ' ' : '';
	return `${fence}${pad}${text}${pad}${fence}`;
}

/** Literal entity-like text must not decode to a different character on paste. */
function escapeEntityText(value: string): string {
	return value.replace(/&(?=#?[0-9A-Za-z]+;)/g, '\\&');
}

/** The whole Markdown fence for a rendered code block, as LH: tildes when the info string has
 * backticks, and a fence longer than any line in the body that could close it. */
export function fencedMarkdown(language: string, meta: string, source: string): string {
	const info = escapeEntityText(
		(meta ? `${language} ${meta}` : language).replace(/\\(?=[!-/:-@[-`{-~])/g, '\\\\')
	)
		.replace(/\r/g, '&#13;')
		.replace(/\n/g, '&#10;');
	const marker = info.includes('`') ? '~' : '`';
	const closers = source.matchAll(marker === '`' ? /^ {0,3}(`+)[\t ]*$/gm : /^ {0,3}(~+)[\t ]*$/gm);
	let length = 3;
	for (const [, run] of closers) length = Math.max(length, run.length + 1);
	const fence = marker.repeat(length);
	const separator = info.startsWith(marker) ? ' ' : '';
	const body = source && !source.endsWith('\n') ? `${source}\n` : source;
	return `${fence}${separator}${info}\n${body}${fence}`;
}

/** Display TeX as pasteable Markdown. */
export function displayMath(tex: string): string {
	return tex ? `$$\n${tex}\n$$` : '';
}

/** Escape literal cell text so a pasted copy reads it back as text; `]` becomes an entity, since
 * `\]` is a legacy display-math delimiter. */
function escapeMarkdownText(value: string): string {
	const escaped = value
		.replace(/[\\`*~[<>$|]/g, '\\$&')
		.replace(/(^|[^\p{L}\p{N}])_|_(?=$|[^\p{L}\p{N}])/gu, (match) => match.replace('_', '\\_'));
	return escapeEntityText(escaped).replace(/\]/g, '&#93;');
}

/** A link destination that reads back intact: in angle brackets unless it is a bare URL. */
export function markdownDestination(url: string): string {
	const bare = /^[^\s()<>\\\p{Cc}]*$/u.test(url);
	return escapeEntityText(
		(bare ? url : `<${url.replace(/[\\<>]/g, '\\$&')}>`).replace(/\|/g, '\\|')
	);
}

function markdownTitle(title: unknown): string {
	return typeof title === 'string' && title
		? ` "${escapeEntityText(title.replace(/["\\|]/g, '\\$&'))}"`
		: '';
}

/** TeX is already source: escape only pipes after an even run of slashes, and fence with a longer
 * dollar run when the TeX has dollars of its own. */
function markdownTableMath(source: string): string {
	const value = source.replace(/(?<!\\)(?:\\\\)*\|/g, (run) => run.slice(0, -1) + '\\|');
	const fence = '$'.repeat(
		Math.max(0, ...(value.match(/\$+/g) ?? []).map((run) => run.length)) + 1
	);
	const pad = /^\$|\$$|^ .* $/.test(value) ? ' ' : '';
	return `${fence}${pad}${value}${pad}${fence}`;
}

function elements(node: Element): Element[] {
	return node.children.filter((child): child is Element => child.type === 'element');
}

function plainText(node: Element): string {
	return node.children
		.map((child) =>
			child.type === 'text' ? child.value : child.type === 'element' ? plainText(child) : ''
		)
		.join('');
}

function annotationTex(node: Element): string | undefined {
	if (node.tagName === 'annotation') return plainText(node);
	for (const child of elements(node)) {
		const tex = annotationTex(child);
		if (tex !== undefined) return tex;
	}
}

function cellMarkdown(node: Element): string {
	const classes = classList(node);
	if (classes.includes('katex')) {
		const tex = annotationTex(node);
		if (tex?.trim()) return markdownTableMath(tex);
		const visual = elements(node).find((child) => classList(child).includes('katex-html'));
		return escapeMarkdownText(plainText(visual ?? node));
	}
	if (node.tagName === 'code') {
		const value = plainText(node).replace(/\r\n?|\n/g, ' ');
		const fence = '`'.repeat(Math.max(0, ...(value.match(/`+/g) ?? []).map((r) => r.length)) + 1);
		const pad = /^`|`$/.test(value) || (/^ .* $/.test(value) && /[^ ]/.test(value)) ? ' ' : '';
		return `${fence}${pad}${value.replace(/\|/g, '\\|')}${pad}${fence}`;
	}
	if (node.tagName === 'img') {
		const src = node.properties.src;
		const alt = escapeMarkdownText(String(node.properties.alt ?? ''));
		return typeof src === 'string' && src
			? `![${alt}](${markdownDestination(src)}${markdownTitle(node.properties.title)})`
			: alt;
	}
	if (node.tagName === 'a' && node.properties.dataFootnoteRef !== undefined) {
		const label = /fn-(.+)$/.exec(String(node.properties.href ?? ''))?.[1];
		if (label) {
			try {
				return `[^${decodeURIComponent(label).replace(/\|/g, '\\|')}]`;
			} catch {
				return escapeMarkdownText(plainText(node));
			}
		}
	}
	const content = node.children
		.map((child) =>
			child.type === 'text'
				? escapeMarkdownText(child.value)
				: child.type === 'element'
					? cellMarkdown(child)
					: ''
		)
		.join('');
	switch (node.tagName) {
		case 'strong':
			return content ? `**${content}**` : '';
		case 'em':
			return content ? `*${content}*` : '';
		case 'del':
			return content ? `~~${content}~~` : '';
		case 'a': {
			const href = node.properties.href;
			return typeof href === 'string' && href
				? `[${content}](${markdownDestination(href)}${markdownTitle(node.properties.title)})`
				: content;
		}
		case 'br':
			return '<br>';
		default:
			return content;
	}
}

function alignment(cell: Element | undefined): string {
	const value = String(cell?.properties.align ?? '');
	const style = String(cell?.properties.style ?? '');
	const styled = /(?:^|;)\s*text-align\s*:\s*(left|center|right)\b/i.exec(style)?.[1];
	return (value || styled || '').toLowerCase();
}

const SEPARATORS: Record<string, string> = { left: ':---', center: ':---:', right: '---:' };

/** The table back to GFM, keeping inline code, emphasis, strikethrough, links, images, footnote
 * references, math and alignment; literal text is escaped so it stays literal. */
export function tableMarkdown(table: Element): string {
	const rows = elements(table)
		.flatMap((child) =>
			child.tagName === 'tr'
				? [child]
				: /^(thead|tbody|tfoot)$/.test(child.tagName)
					? elements(child).filter((row) => row.tagName === 'tr')
					: []
		)
		.map((row) => elements(row).filter((cell) => cell.tagName === 'th' || cell.tagName === 'td'));
	const header = rows[0];
	if (!header?.length) return '';
	const separator = header.map((_, index) => {
		const align = rows.map((row) => alignment(row[index])).find(Boolean) ?? '';
		return SEPARATORS[align] ?? '---';
	});
	const line = (cells: string[]) => `| ${cells.join(' | ')} |`;
	const row = (cells: Element[]) =>
		line(
			cells.map((cell) =>
				cellMarkdown(cell)
					.replace(/\r\n?|\n/g, ' ')
					.trim()
			)
		);
	return [row(header), line(separator), ...rows.slice(1).map(row)].join('\n');
}

export function alertContent(node: Element): { kind: string; children: RootContent[] } | null {
	const paragraph = node.children.find((n) => n.type === 'element' && n.tagName === 'p');
	if (paragraph?.type !== 'element' || paragraph.children[0]?.type !== 'text') return null;
	const match = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*(?:\n|$)/i.exec(
		paragraph.children[0].value
	);
	if (!match) return null;
	const rest: ElementContent[] = [
		{ type: 'text', value: paragraph.children[0].value.slice(match[0].length) },
		...paragraph.children.slice(1)
	];
	while (
		rest[0] &&
		((rest[0].type === 'text' && !rest[0].value.trim()) ||
			(rest[0].type === 'element' && rest[0].tagName === 'br'))
	)
		rest.shift();
	return {
		kind: match[1].toUpperCase(),
		children: node.children.flatMap((n) =>
			n === paragraph ? (rest.length ? [{ ...paragraph, children: rest }] : []) : [n]
		)
	};
}
