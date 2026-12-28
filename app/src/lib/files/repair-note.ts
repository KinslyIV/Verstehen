const EMPTY_LINE = /^((?:[ \t]*>)*[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+(?:\[[ xX]\][ \t]+)?)?)<br \/>$/;
const TABLE_ROW = /^[ \t>]*\|/;
const EMPTY_CELL = /\|[ \t]*<br \/>[ \t]*(?=\|)/g;
const NOTE_IMAGE = /!\[([^\]]*)\]\(([^()\s]*\.assets\/\d{8}-\d{6}-[0-9a-f]{6}-[^()\s]*)/g;

/** Fixes what earlier versions saved and Obsidian misreads: `<br />` lines and image links. */
export function repairNote(markdown: string): string {
	const lines: string[] = [];
	let fence: string | null = null;
	let removed = false;
	for (const line of markdown.split('\n')) {
		const afterRemoved = removed;
		removed = false;
		const mark = /^[ \t>]*(`{3,}|~{3,})(.*)$/.exec(line);
		if (fence) {
			if (mark?.[1].startsWith(fence) && !mark[2].trim()) fence = null;
			lines.push(line);
			continue;
		}
		if (mark) fence = mark[1];
		const empty = EMPTY_LINE.exec(line);
		if (empty) {
			const prefix = empty[1].trimEnd();
			removed = !prefix && (lines.length === 0 || lines.at(-1) === '');
			if (!removed) lines.push(prefix);
			continue;
		}
		if (afterRemoved && line === '') continue;
		const row = TABLE_ROW.test(line) ? line.replace(EMPTY_CELL, '|  ') : line;
		lines.push(
			row.replace(NOTE_IMAGE, (_match, alt: string, src: string) => {
				const path = src.replace(/%(?:2C|3B|40|26|3D|2B|24)/gi, decodeURIComponent);
				return `![${alt === '1.00' ? '' : alt}](${path}`;
			})
		);
	}
	return lines.join('\n');
}
