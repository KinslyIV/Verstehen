import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import FileSelectionAsk from './file-selection-ask.svelte';

let viewport: HTMLElement;
afterEach(() => {
	window.getSelection()?.removeAllRanges();
	viewport?.remove();
});

function selectNotes() {
	viewport = document.createElement('div');
	viewport.innerHTML = '<p>Entropy never decreases.</p>';
	document.body.append(viewport);
	const range = document.createRange();
	range.selectNodeContents(viewport.querySelector('p')!.firstChild!);
	window.getSelection()!.removeAllRanges();
	window.getSelection()!.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));
}

const fileProps = () => ({
	viewport,
	path: '/n/notes.md',
	kind: 'markdown' as const,
	canAsk: true,
	canSideChat: true,
	onask: vi.fn(),
	onsidechat: vi.fn()
});

test('ask_quotes_the_selected_file_passage', async () => {
	selectNotes();
	const props = fileProps();
	const screen = await render(FileSelectionAsk, props);
	await screen.getByRole('button', { name: 'Ask', exact: true }).click();
	expect(props.onask).toHaveBeenCalledWith({
		path: '/n/notes.md',
		name: 'notes.md',
		page: null,
		quote: 'Entropy never decreases.'
	});
	expect(props.onsidechat).not.toHaveBeenCalled();
});

test('side_chat_starts_a_side_question_with_the_passage_under_its_source', async () => {
	selectNotes();
	const props = fileProps();
	const screen = await render(FileSelectionAsk, props);
	await screen.getByRole('button', { name: 'Side chat' }).click();
	expect(props.onsidechat).toHaveBeenCalledWith('[notes.md]\nEntropy never decreases.');
	expect(props.onask).not.toHaveBeenCalled();
});

test('side_chat_is_disabled_until_the_lesson_has_a_step', async () => {
	selectNotes();
	const screen = await render(FileSelectionAsk, {
		viewport,
		path: '/n/notes.md',
		kind: 'markdown',
		canAsk: false,
		askDisabledReason: 'Max 5 quotes',
		canSideChat: false,
		onask: vi.fn(),
		onsidechat: vi.fn()
	});
	await expect.element(screen.getByRole('button', { name: 'Max 5 quotes' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Side chat' })).toBeDisabled();
});
