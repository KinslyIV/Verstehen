import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import CodeBlock from './code-block.svelte';
import { cachedHighlight, highlightCode } from './code-highlight';
import type { HighlightedCode } from './code-lines';

vi.mock('./code-highlight', () => ({ cachedHighlight: vi.fn(), highlightCode: vi.fn() }));

const colored = (source: string): HighlightedCode => ({
	source,
	language: 'ts',
	lines: source.split('\n').map((line) => [{ content: line, color: 'rgb(1, 2, 3)' }])
});
const code = () => document.querySelector('[data-testid="md-code"] code')!;
const coloredText = () =>
	[...code().querySelectorAll<HTMLElement>('.code-line span')]
		.filter((span) => span.style.color === 'rgb(1, 2, 3)')
		.map((span) => span.textContent)
		.join('');

test('code_block_keeps_old_colors_and_shows_new_text_while_highlighting_catches_up', async () => {
	vi.mocked(cachedHighlight).mockReturnValue(null);
	const pending: ((value: HighlightedCode) => void)[] = [];
	vi.mocked(highlightCode).mockImplementation(
		() => new Promise<HighlightedCode>((resolve) => pending.push(resolve))
	);
	const screen = await render(CodeBlock, { source: 'const a', language: 'ts' });
	expect(code().textContent).toContain('const a');
	await expect.poll(() => pending.length).toBe(1);
	pending[0](colored('const a'));
	await expect.poll(coloredText).toBe('const a');

	await screen.rerender({ source: 'const a = 1' });
	await screen.rerender({ source: 'const a = 12' });
	expect(code().textContent).toContain('const a = 12');
	expect(coloredText()).toBe('const a');
	await expect.poll(() => pending.length).toBe(2);
	pending[1](colored('const a = 12'));
	await expect.poll(coloredText).toBe('const a = 12');
	expect(vi.mocked(highlightCode)).toHaveBeenCalledTimes(2);
});

test('code_block_uses_cached_highlighting_on_the_first_render', async () => {
	vi.mocked(highlightCode).mockClear();
	vi.mocked(cachedHighlight).mockReturnValue(colored('let b'));
	await render(CodeBlock, { source: 'let b', language: 'ts' });
	await expect.poll(coloredText).toBe('let b');
	expect(vi.mocked(highlightCode)).not.toHaveBeenCalled();
});
