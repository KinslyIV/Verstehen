export interface CodeToken {
	content: string;
	color?: string;
	htmlStyle?: Record<string, string>;
}

export interface HighlightedCode {
	source: string;
	language: string;
	lines: CodeToken[][];
}

export function plainLines(source: string): CodeToken[][] {
	return source.split('\n').map((line) => [{ content: line }]);
}

/** Lines to show for `source`: highlighted tokens, plus any text typed since, left uncolored. */
export function displayLines(
	source: string,
	language: string,
	highlighted: HighlightedCode | null
): CodeToken[][] {
	if (!highlighted || highlighted.language !== language || !source.startsWith(highlighted.source))
		return plainLines(source);
	if (highlighted.source === source) return highlighted.lines;
	const [continuation, ...rest] = source.slice(highlighted.source.length).split('\n');
	const lines = highlighted.lines.map((line) => [...line]);
	if (lines.length === 0) lines.push([]);
	lines[lines.length - 1].push({ content: continuation });
	return [...lines, ...rest.map((line): CodeToken[] => [{ content: line }])];
}
