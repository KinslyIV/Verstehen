export type DiffKind = 'same' | 'removed' | 'added';
export interface DiffLine {
	kind: DiffKind;
	text: string;
}
export type DiffRow = DiffLine | { kind: 'gap'; count: number };

/** Largest changed region, in line pairs, compared line by line; beyond it the region is replaced whole. */
const MAX_COMPARED = 4_000_000;

/** The shortest line diff of two texts (longest common subsequence). */
export function lineDiff(before: string, after: string): DiffLine[] {
	const a = before.split('\n');
	const b = after.split('\n');
	let start = 0;
	while (start < a.length && start < b.length && a[start] === b[start]) start++;
	let end = 0;
	while (
		end < a.length - start &&
		end < b.length - start &&
		a[a.length - 1 - end] === b[b.length - 1 - end]
	)
		end++;
	const same = (text: string): DiffLine => ({ kind: 'same', text });
	return [
		...a.slice(0, start).map(same),
		...changedLines(a.slice(start, a.length - end), b.slice(start, b.length - end)),
		...a.slice(a.length - end).map(same)
	];
}

function changedLines(a: string[], b: string[]): DiffLine[] {
	const lines: DiffLine[] = [];
	let i = 0;
	let j = 0;
	if (a.length * b.length <= MAX_COMPARED) {
		const width = b.length + 1;
		const common = new Uint32Array((a.length + 1) * width);
		for (let x = a.length - 1; x >= 0; x--)
			for (let y = b.length - 1; y >= 0; y--)
				common[x * width + y] =
					a[x] === b[y]
						? common[(x + 1) * width + y + 1]! + 1
						: Math.max(common[(x + 1) * width + y]!, common[x * width + y + 1]!);
		while (i < a.length && j < b.length) {
			if (a[i] === b[j]) {
				lines.push({ kind: 'same', text: a[i]! });
				i++;
				j++;
			} else if (common[(i + 1) * width + j]! >= common[i * width + j + 1]!)
				lines.push({ kind: 'removed', text: a[i++]! });
			else lines.push({ kind: 'added', text: b[j++]! });
		}
	}
	while (i < a.length) lines.push({ kind: 'removed', text: a[i++]! });
	while (j < b.length) lines.push({ kind: 'added', text: b[j++]! });
	return lines;
}

/** Replace long unchanged runs with a gap row, keeping `context` lines around every change. */
export function collapseUnchanged(lines: DiffLine[], context = 3): DiffRow[] {
	const kept = new Array<boolean>(lines.length).fill(false);
	lines.forEach((line, index) => {
		if (line.kind === 'same') return;
		const to = Math.min(lines.length - 1, index + context);
		for (let i = Math.max(0, index - context); i <= to; i++) kept[i] = true;
	});
	const rows: DiffRow[] = [];
	let hidden = 0;
	lines.forEach((line, index) => {
		if (!kept[index]) {
			hidden++;
			return;
		}
		if (hidden) rows.push({ kind: 'gap', count: hidden });
		hidden = 0;
		rows.push(line);
	});
	if (hidden) rows.push({ kind: 'gap', count: hidden });
	return rows;
}
