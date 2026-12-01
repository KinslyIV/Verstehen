import { expect, test } from 'vitest';
import { collapseUnchanged, lineDiff } from './line-diff.js';

test('line_diff_keeps_common_lines_and_marks_removed_before_added', () => {
	expect(lineDiff('a\nb\nc\nd', 'a\nB\nc\nd\ne')).toEqual([
		{ kind: 'same', text: 'a' },
		{ kind: 'removed', text: 'b' },
		{ kind: 'added', text: 'B' },
		{ kind: 'same', text: 'c' },
		{ kind: 'same', text: 'd' },
		{ kind: 'added', text: 'e' }
	]);
});

test('collapsed_diff_keeps_context_around_changes_and_counts_hidden_lines', () => {
	const before = Array.from({ length: 20 }, (_, i) => `line ${i}`);
	const after = before.with(10, 'changed');
	const rows = collapseUnchanged(lineDiff(before.join('\n'), after.join('\n')), 2);
	expect(rows[0]).toEqual({ kind: 'gap', count: 8 });
	expect(rows.at(-1)).toEqual({ kind: 'gap', count: 7 });
	expect(rows).toHaveLength(8);
});
