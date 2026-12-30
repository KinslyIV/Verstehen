import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import CodeBlock from './code-block.svelte';

afterEach(() => vi.unstubAllGlobals());

test('code_is_colored_for_both_themes_where_webassembly_is_refused', async () => {
	vi.stubGlobal('WebAssembly', undefined);
	const { container } = await render(CodeBlock, { source: 'const answer = 42;', language: 'ts' });
	const colors = (read: (style: CSSStyleDeclaration) => string) =>
		new Set(
			[...container.querySelectorAll<HTMLElement>('.code-line span[style]')].map((span) =>
				read(span.style)
			)
		).size;
	/** The first highlight loads Shiki and the grammar, which a busy run takes seconds over. */
	await expect.poll(() => colors((style) => style.color), { timeout: 10_000 }).toBeGreaterThan(1);
	expect(colors((style) => style.getPropertyValue('--shiki-dark'))).toBeGreaterThan(1);
});
