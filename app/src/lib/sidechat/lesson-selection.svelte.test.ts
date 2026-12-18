import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import LessonSelection from './lesson-selection.svelte';
import { SIDE_QUOTE_MAX_CHARS } from './thread.js';

let viewport: HTMLElement;
afterEach(() => {
	window.getSelection()?.removeAllRanges();
	viewport?.remove();
});

function tutorText(text: string) {
	viewport = document.createElement('div');
	viewport.innerHTML = `<div data-source-entry-id="tutor-1"><p>${text}</p></div>`;
	document.body.append(viewport);
	const node = viewport.querySelector('p')!.firstChild!;
	const range = document.createRange();
	range.selectNodeContents(node);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));
}

const props = () => ({
	viewport,
	canAsk: true,
	segmentFor: (entryId: string) => (entryId === 'tutor-1' ? 'segment-1' : undefined),
	onask: vi.fn(),
	onsidechat: vi.fn()
});

test('selecting_tutor_text_offers_ask_and_side_chat_and_ask_quotes_the_passage', async () => {
	tutorText('Priors update with evidence.');
	const handlers = props();
	const screen = await render(LessonSelection, handlers);
	await expect.element(screen.getByTestId('selection-toolbar')).toBeVisible();
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	expect(handlers.onask).toHaveBeenCalledWith({
		entry_id: 'tutor-1',
		quote: 'Priors update with evidence.'
	});
	expect(handlers.onsidechat).not.toHaveBeenCalled();
	await expect.element(screen.getByTestId('selection-toolbar')).not.toBeInTheDocument();
});

test('side_chat_opens_the_selected_messages_segment_with_the_passage', async () => {
	tutorText('Priors update with evidence.');
	const handlers = props();
	const screen = await render(LessonSelection, handlers);
	await screen.getByRole('button', { name: 'Side chat' }).click();
	expect(handlers.onsidechat).toHaveBeenCalledWith('segment-1', 'Priors update with evidence.');
	expect(handlers.onask).not.toHaveBeenCalled();
});

test('a_message_without_a_segment_can_be_quoted_but_not_asked_about_aside', async () => {
	tutorText('Priors update with evidence.');
	const screen = await render(LessonSelection, { ...props(), segmentFor: () => undefined });
	await expect.element(screen.getByRole('button', { name: 'Side chat' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Ask', exact: true })).toBeEnabled();
});

test('a_full_composer_disables_ask_with_the_reason', async () => {
	tutorText('Priors update with evidence.');
	const screen = await render(LessonSelection, { ...props(), canAsk: false });
	await expect.element(screen.getByRole('button', { name: 'Max 5 quotes' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Side chat' })).toBeEnabled();
});

test('a_selection_over_the_quote_limit_asks_to_be_shortened', async () => {
	tutorText('a'.repeat(SIDE_QUOTE_MAX_CHARS + 1));
	const screen = await render(LessonSelection, props());
	await expect.element(screen.getByRole('button', { name: 'Shorten selection' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Side chat' })).toBeDisabled();
});

test('text_outside_tutor_messages_shows_no_toolbar', async () => {
	viewport = document.createElement('div');
	viewport.innerHTML = '<p>Your own message</p>';
	document.body.append(viewport);
	const range = document.createRange();
	range.selectNodeContents(viewport.querySelector('p')!.firstChild!);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));
	const screen = await render(LessonSelection, props());
	await expect.element(screen.getByTestId('selection-toolbar')).not.toBeInTheDocument();
});

test('a_touch_gesture_the_browser_takes_over_still_offers_the_toolbar', async () => {
	tutorText('Priors update with evidence.');
	const screen = await render(LessonSelection, props());
	document.dispatchEvent(new PointerEvent('pointerdown', { pointerType: 'touch' }));
	await expect.element(screen.getByTestId('selection-toolbar')).not.toBeInTheDocument();
	document.dispatchEvent(new PointerEvent('pointercancel', { pointerType: 'touch' }));
	document.dispatchEvent(new Event('selectionchange'));
	await expect.element(screen.getByTestId('selection-toolbar')).toBeVisible();
});

test('a_selection_spilling_past_tutor_text_quotes_only_the_tutor_text', async () => {
	tutorText('Priors update with evidence.');
	viewport.insertAdjacentHTML('beforeend', '<p>an option</p>');
	const spill = document.createRange();
	spill.setStart(viewport.querySelector('p')!.firstChild!, 0);
	spill.setEnd(viewport.lastElementChild!.firstChild!, 2);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(spill);
	document.dispatchEvent(new Event('selectionchange'));
	const handlers = props();
	const screen = await render(LessonSelection, handlers);
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	expect(handlers.onask).toHaveBeenCalledWith({
		entry_id: 'tutor-1',
		quote: 'Priors update with evidence.'
	});
});

test('a_selection_ending_in_another_message_offers_nothing', async () => {
	tutorText('Priors update with evidence.');
	viewport.insertAdjacentHTML('beforeend', '<div data-source-entry-id="tutor-2">Next</div>');
	const across = document.createRange();
	across.setStart(viewport.querySelector('p')!.firstChild!, 0);
	across.setEnd(viewport.lastElementChild!.firstChild!, 2);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(across);
	const screen = await render(LessonSelection, props());
	document.dispatchEvent(new Event('selectionchange'));
	await expect.element(screen.getByTestId('selection-toolbar')).not.toBeInTheDocument();
});

test('a_triple_click_ending_at_the_start_of_the_next_message_quotes_the_first_message', async () => {
	tutorText('The height is constant.');
	viewport.insertAdjacentHTML('beforeend', '<div data-source-entry-id="tutor-2"><p>Next</p></div>');
	const triple = document.createRange();
	triple.setStart(viewport.querySelector('p')!.firstChild!, 0);
	triple.setEnd(viewport.lastElementChild!.querySelector('p')!.firstChild!, 0);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(triple);
	const handlers = props();
	const screen = await render(LessonSelection, handlers);
	document.dispatchEvent(new Event('selectionchange'));
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	expect(handlers.onask).toHaveBeenCalledWith({
		entry_id: 'tutor-1',
		quote: 'The height is constant.'
	});
});

test('quoted_code_is_a_fence_that_keeps_its_lines_and_leaves_out_the_line_numbers', async () => {
	viewport = document.createElement('div');
	const line = (n: number, text: string) =>
		`<span class="code-line"><span class="select-none">${n}</span><span>${text}</span></span>`;
	viewport.innerHTML = `<div data-source-entry-id="tutor-1"><pre><code>${line(1, 'a = 1')}${line(2, 'b = 2')}</code></pre></div>`;
	document.body.append(viewport);
	window.getSelection()!.selectAllChildren(viewport.firstElementChild!);
	const handlers = props();
	const screen = await render(LessonSelection, handlers);
	document.dispatchEvent(new Event('selectionchange'));
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	expect(handlers.onask).toHaveBeenCalledWith({
		entry_id: 'tutor-1',
		quote: '```\na = 1\nb = 2\n```'
	});
});
