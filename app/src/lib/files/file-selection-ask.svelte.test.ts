import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import FileSelectionAsk from './file-selection-ask.svelte';

let host: HTMLElement;
afterEach(() => {
	window.getSelection()?.removeAllRanges();
	host?.remove();
});

function documentWith(html: string): HTMLElement {
	host = document.createElement('div');
	host.innerHTML = html;
	document.body.append(host);
	return host;
}

function selectAll(element: Element) {
	const text = element.firstChild as Text;
	window.getSelection()!.setBaseAndExtent(text, 0, text, text.length);
	document.dispatchEvent(new Event('selectionchange'));
}

const pdfHtml =
	'<div data-page-number="12"><div class="textLayer"><span>Entropy grows</span></div></div>';

async function mount(viewport: HTMLElement, props: Record<string, unknown> = {}) {
	const onask = vi.fn();
	const onsidechat = vi.fn();
	const screen = await render(FileSelectionAsk, {
		viewport,
		path: '/notes/lecture4.pdf',
		kind: 'pdf',
		canAsk: true,
		canSideChat: true,
		onask,
		onsidechat,
		...props
	});
	return { screen, onask, onsidechat };
}

test('a_pdf_selection_offers_ask_and_side_chat_with_the_exact_reference_and_quote', async () => {
	const viewport = documentWith(pdfHtml);
	const { screen, onask, onsidechat } = await mount(viewport);
	selectAll(viewport.querySelector('span')!);
	await screen.getByTestId('file-selection-ask').click();
	expect(onask).toHaveBeenCalledWith({
		path: '/notes/lecture4.pdf',
		name: 'lecture4.pdf',
		page: 12,
		quote: 'Entropy grows'
	});
	selectAll(viewport.querySelector('span')!);
	await screen.getByTestId('file-selection-side-chat').click();
	expect(onsidechat).toHaveBeenCalledWith('[lecture4.pdf · p. 12]\nEntropy grows');
	await expect.element(screen.getByTestId('file-selection-toolbar')).not.toBeInTheDocument();
});

test('ask_is_disabled_with_a_reason_while_side_chat_stays_available', async () => {
	const viewport = documentWith(pdfHtml);
	const { screen } = await mount(viewport, {
		canAsk: false,
		askDisabledReason: 'Finish or dismiss question first'
	});
	selectAll(viewport.querySelector('span')!);
	const ask = screen.getByTestId('file-selection-ask');
	await expect.element(ask).toBeDisabled();
	expect(ask.element().textContent).toContain('Finish or dismiss question first');
	await expect.element(screen.getByTestId('file-selection-side-chat')).toBeEnabled();
});

test('side_chat_is_disabled_until_a_segment_exists', async () => {
	const viewport = documentWith(pdfHtml);
	const { screen } = await mount(viewport, { canSideChat: false });
	selectAll(viewport.querySelector('span')!);
	await expect.element(screen.getByTestId('file-selection-side-chat')).toBeDisabled();
	await expect.element(screen.getByTestId('file-selection-ask')).toBeEnabled();
});

test('a_selection_over_four_thousand_characters_must_be_shortened', async () => {
	const viewport = documentWith(`<p>${'a'.repeat(4_001)}</p>`);
	const { screen } = await mount(viewport, { kind: 'markdown', path: '/notes/a.md' });
	selectAll(viewport.querySelector('p')!);
	const ask = screen.getByTestId('file-selection-ask');
	await expect.element(ask).toBeDisabled();
	expect(ask.element().textContent).toContain('Shorten selection');
	await expect.element(screen.getByTestId('file-selection-side-chat')).toBeDisabled();
});
