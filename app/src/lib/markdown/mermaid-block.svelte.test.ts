import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import MarkdownBlock from './markdown-block.svelte';
import { renderMermaid, renderMermaidNow } from './mermaid-render';

vi.mock('./mermaid-render', () => ({
	renderMermaid: vi.fn(),
	renderMermaidNow: vi.fn(() => null)
}));

const fence = (body: string) => '```mermaid\n' + body + '\n```';
const diagram = () => document.querySelector('[data-testid="md-mermaid"] .diagram')?.innerHTML;

test('mermaid_keeps_the_last_diagram_while_a_half_streamed_update_renders_or_fails', async () => {
	let finishSecond!: (svg: string) => void;
	vi.mocked(renderMermaid)
		.mockResolvedValueOnce('<svg>first</svg>')
		.mockImplementationOnce(() => new Promise((resolve) => (finishSecond = resolve)))
		.mockRejectedValueOnce(new Error('half a diagram'));
	const screen = await render(MarkdownBlock, {
		source: fence('graph LR\n A --> B'),
		streaming: true
	});
	await expect.poll(diagram).toContain('first');

	await screen.rerender({ source: fence('graph LR\n A --> B\n B --> C') });
	await expect.poll(() => vi.mocked(renderMermaid).mock.calls.length).toBe(2);
	expect(diagram()).toContain('first');
	expect(document.body.textContent).not.toContain('Rendering diagram');
	finishSecond('<svg>second</svg>');
	await expect.poll(diagram).toContain('second');

	await screen.rerender({ source: fence('graph LR\n A --> B\n B --> C\n C -') });
	await expect.poll(() => vi.mocked(renderMermaid).mock.calls.length).toBe(3);
	await new Promise((resolve) => setTimeout(resolve, 50));
	expect(diagram()).toContain('second');
	expect(document.body.textContent).not.toContain('Diagram failed to render');
});

test('mermaid_shows_the_error_once_the_block_is_settled', async () => {
	vi.mocked(renderMermaid).mockReset();
	vi.mocked(renderMermaid)
		.mockResolvedValueOnce('<svg>ok</svg>')
		.mockRejectedValue(new Error('bad'));
	const screen = await render(MarkdownBlock, {
		source: fence('graph LR\n A --> B'),
		streaming: true
	});
	await expect.poll(diagram).toContain('ok');
	await screen.rerender({ source: fence('not a diagram') });
	await new Promise((resolve) => setTimeout(resolve, 400));
	expect(document.body.textContent).not.toContain('Diagram failed to render');
	await screen.rerender({ streaming: false });
	await expect.element(page.getByText('Diagram failed to render')).toBeVisible();
	expect(document.querySelector('.diagram')).toBeNull();
});

test('a_settled_diagram_shows_in_its_first_frame_once_the_renderer_is_loaded', async () => {
	vi.mocked(renderMermaid).mockReset();
	vi.mocked(renderMermaidNow).mockReturnValueOnce('<svg>at once</svg>');
	render(MarkdownBlock, { source: fence('graph LR\n A --> B'), streaming: false });
	await new Promise((resolve) => requestAnimationFrame(resolve));
	expect(diagram()).toContain('at once');
	expect(document.body.textContent).not.toContain('Rendering diagram');
	expect(renderMermaid).not.toHaveBeenCalled();
});
