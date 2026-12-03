import { expect, test } from 'vitest';
import { displayLines, plainLines, type HighlightedCode } from './code-lines';

const highlighted: HighlightedCode = {
	source: 'const a',
	language: 'ts',
	lines: [[{ content: 'const', color: '#d73a49' }, { content: ' a' }]]
};
const text = (lines: ReturnType<typeof displayLines>) =>
	lines.map((line) => line.map((token) => token.content).join(''));

test('code_lines_show_highlighted_tokens_when_the_source_matches', () => {
	expect(displayLines('const a', 'ts', highlighted)).toBe(highlighted.lines);
});

test('code_lines_keep_old_colors_and_append_the_new_text_uncolored', () => {
	const lines = displayLines('const a = 1;\nlet b', 'ts', highlighted);
	expect(text(lines)).toEqual(['const a = 1;', 'let b']);
	expect(lines[0][0].color).toBe('#d73a49');
	expect(lines[0].at(-1)?.color).toBeUndefined();
	expect(highlighted.lines[0]).toHaveLength(2);
});

test('code_lines_fall_back_to_plain_text_when_unrelated_to_the_highlight', () => {
	expect(displayLines('other', 'ts', highlighted)).toEqual(plainLines('other'));
	expect(displayLines('const a', 'py', highlighted)).toEqual(plainLines('const a'));
	expect(displayLines('x', 'ts', null)).toEqual(plainLines('x'));
});

test('code_lines_keep_blank_lines_in_plain_text', () => {
	expect(text(plainLines('a\n\nb'))).toEqual(['a', '', 'b']);
});
