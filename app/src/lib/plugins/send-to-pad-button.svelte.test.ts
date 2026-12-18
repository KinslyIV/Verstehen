import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import MermaidBlock from '#lib/markdown/mermaid-block.svelte';
import VisualCard from '#lib/jobs/visual-card.svelte';
import { drawingPad } from './drawing-pad-link.svelte.js';
import type { DrawingPadItem } from './types.js';

const SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><rect /></svg>';
const button = page.getByRole('button', { name: 'Send to Drawing Pad' });
let unregister: () => void = () => {};

function connect(clients: number) {
	const sender = vi.fn<(item: DrawingPadItem) => Promise<{ clients: number }>>(async () => ({
		clients
	}));
	unregister = drawingPad.register(sender);
	return sender;
}

afterEach(() => unregister());

test('a_figure_is_sent_with_its_size_and_only_offers_the_button_while_the_pad_is_on', async () => {
	await render(VisualCard, { result: { svg: SVG }, inverted: false, oninvert: () => {} });
	await expect.element(page.getByTestId('visual-card')).toBeVisible();
	await expect.element(button).not.toBeInTheDocument();
	const sender = connect(1);
	await button.click();
	await expect.element(page.getByTestId('send-to-pad')).toHaveTextContent('Sent to pad');
	expect(sender.mock.lastCall![0]).toMatchObject({
		kind: 'image',
		mimeType: 'image/svg+xml',
		width: 40,
		height: 20
	});
});

test('a_diagram_is_sent_as_source_and_svg_and_says_when_no_pad_is_open', async () => {
	const sender = connect(0);
	await render(MermaidBlock, { source: 'graph LR\n  A --> B' });
	await button.click();
	await expect
		.element(page.getByTestId('send-to-pad'))
		.toHaveTextContent('Open Drawing Pad on your tablet first');
	const item = sender.mock.lastCall![0];
	expect(item).toMatchObject({ kind: 'mermaid', source: 'graph LR\n  A --> B' });
	expect(item.kind === 'mermaid' && item.svgDataUrl).toContain('data:image/svg+xml');
});
