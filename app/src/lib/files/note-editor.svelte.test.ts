import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import NoteEditor from './note-editor.svelte';

test('mermaid_code_blocks_render_svg_previews_alongside_latex_blocks', async () => {
	const markdown = [
		'```mermaid',
		'graph LR',
		'  A[Input] --> B[Output]',
		'```',
		'',
		'$$',
		'E = mc^2',
		'$$',
		''
	].join('\n');

	render(NoteEditor, {
		path: '/tmp/diagram.md',
		text: markdown,
		onchange: vi.fn(),
		onerror: vi.fn(),
		onmathpicker: vi.fn()
	});

	await expect
		.poll(() => document.querySelector('[data-testid="note-mermaid"] svg')?.textContent, {
			timeout: 15000
		})
		.toContain('Input');
	await expect
		.poll(() => document.querySelector('[data-testid="note-editor"] .katex')?.textContent, {
			timeout: 15000
		})
		.toContain('mc2');

	const mermaidBlock = document
		.querySelector('[data-testid="note-mermaid"]')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	const latexBlock = document
		.querySelector('[data-testid="note-editor"] .katex')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	await expect
		.poll(() => mermaidBlock.querySelector('.codemirror-host')?.classList.contains('hidden'))
		.toBe(true);
	expect(latexBlock.querySelector('.codemirror-host')?.classList.contains('hidden')).toBe(false);

	mermaidBlock.querySelector<HTMLButtonElement>('.preview-toggle-button')!.click();
	await expect
		.poll(() => mermaidBlock.querySelector('.codemirror-host')?.classList.contains('hidden'))
		.toBe(false);
});

test('invalid_mermaid_syntax_shows_an_inline_preview_error_and_keeps_source_visible', async () => {
	render(NoteEditor, {
		path: '/tmp/broken.md',
		text: '```mermaid\nnot a valid diagram\n```\n',
		onchange: vi.fn(),
		onerror: vi.fn(),
		onmathpicker: vi.fn()
	});

	await expect.element(page.getByTestId('note-mermaid-error')).toBeVisible();
	const brokenBlock = document
		.querySelector('[data-testid="note-mermaid-error"]')!
		.closest<HTMLElement>('.milkdown-code-block')!;
	expect(brokenBlock.querySelector('.codemirror-host')?.classList.contains('hidden')).toBe(false);
});
