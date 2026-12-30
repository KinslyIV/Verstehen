import { mount, unmount } from 'svelte';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { cdp, userEvent } from 'vitest/browser';
import MarkdownInput from './markdown-input.svelte';

type Props = Parameters<typeof render<typeof MarkdownInput>>[1];

async function setup(props: Props = {}) {
	const values: string[] = [];
	const keys = vi.fn();
	const screen = await render(MarkdownInput, {
		'aria-label': 'Message',
		oninput: (value: string) => values.push(value),
		onkeydown: keys,
		...props
	});
	const box = screen.getByRole('textbox', { name: 'Message' });
	await box.click();
	const last = () => values.at(-1);
	return { screen, box, keys, last };
}

test('typed_markdown_formats_live_and_emits_its_source', async () => {
	const { box, last } = await setup();
	await userEvent.keyboard('**bold** and *it* and `code` and ~~gone~~');
	await expect.element(box.getByText('bold')).toHaveProperty('tagName', 'STRONG');
	await expect.element(box.getByText('it', { exact: true })).toHaveProperty('tagName', 'EM');
	await expect.element(box.getByText('code')).toHaveProperty('tagName', 'CODE');
	await expect.element(box.getByText('gone')).toHaveProperty('tagName', 'DEL');
	expect(last()).toBe('**bold** and *it* and `code` and ~~gone~~');
});

test('plain_text_is_kept_as_typed_without_escapes', async () => {
	const { screen, last } = await setup();
	const text = 'CALL probe {"options":[{"label":"x_1"}]} and 2*3 <b> 1. not';
	await screen.getByRole('textbox', { name: 'Message' }).fill(text);
	expect(last()).toBe(text);
});

test('typed_link_becomes_a_link', async () => {
	const { box, last } = await setup();
	await userEvent.keyboard('see [[docs](https://example.com)');
	await expect.element(box.getByRole('link', { name: 'docs' })).toBeInTheDocument();
	expect(last()).toBe('see [docs](https://example.com)');
});

test('typed_block_markers_become_blocks', async () => {
	const { box, last } = await setup();
	await userEvent.keyboard('# Title');
	await expect.element(box.getByRole('heading', { name: 'Title' })).toBeInTheDocument();
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}> quoted');
	await expect.element(box.getByText('quoted')).toBeInTheDocument();
	expect(box.element().querySelector('blockquote')?.textContent).toBe('quoted');
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}');
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}---');
	expect(box.element().querySelector('hr')).not.toBeNull();
	expect(last()).toMatch(/^# Title\n\n> quoted\n\n\*\*\*$/);
});

test('enter_forwards_to_the_parent_but_shift_enter_starts_a_new_line', async () => {
	const { keys, last } = await setup();
	await userEvent.keyboard('one{Shift>}{Enter}{/Shift}two');
	expect(last()).toBe('one\n\ntwo');
	expect(keys.mock.calls.some(([event]) => event.key === 'Enter' && !event.shiftKey)).toBe(false);
	await userEvent.keyboard('{Enter}');
	expect(keys).toHaveBeenLastCalledWith(expect.objectContaining({ key: 'Enter', shiftKey: false }));
});

test('enter_continues_a_list_and_exits_it_when_empty', async () => {
	const { box, keys, last } = await setup();
	await userEvent.keyboard('- one{Enter}two');
	expect(box.element().querySelectorAll('li')).toHaveLength(2);
	expect(keys.mock.calls.some(([event]) => event.key === 'Enter')).toBe(false);
	await userEvent.keyboard('{Enter}{Enter}after');
	expect(box.element().querySelectorAll('li')).toHaveLength(2);
	expect(last()).toMatch(/^[-*] one\n[-*] two\n\nafter$/);
	await userEvent.keyboard('{Enter}');
	expect(keys).toHaveBeenCalledWith(expect.objectContaining({ key: 'Enter' }));
});

test('ordered_and_task_lists_format_live', async () => {
	const { box, last } = await setup();
	await userEvent.keyboard('1. first{Enter}second');
	expect(box.element().querySelectorAll('ol li')).toHaveLength(2);
	expect(last()).toBe('1. first\n2. second');
	await userEvent.keyboard('{Enter}{Enter}- [[ ] task');
	expect(box.element().querySelector('li[data-item-type="task"]')).not.toBeNull();
	expect(last()).toMatch(/\[ \] task$/);
});

test('enter_inside_a_code_fence_adds_a_line_and_closing_fence_exits', async () => {
	const { box, keys, last } = await setup();
	await userEvent.keyboard('```py{Enter}a = 1{Enter}b = 2');
	expect(box.element().querySelector('pre')?.textContent).toBe('a = 1\nb = 2');
	expect(keys.mock.calls.some(([event]) => event.key === 'Enter')).toBe(false);
	await userEvent.keyboard('{Enter}```{Enter}after');
	expect(last()).toBe('```py\na = 1\nb = 2\n```\n\nafter');
});

test('mod_enter_always_forwards_even_inside_lists_and_code', async () => {
	const { keys } = await setup();
	await userEvent.keyboard('- item{Control>}{Enter}{/Control}');
	expect(keys).toHaveBeenLastCalledWith(expect.objectContaining({ key: 'Enter', ctrlKey: true }));
	await userEvent.keyboard('{Meta>}{Enter}{/Meta}');
	expect(keys).toHaveBeenLastCalledWith(expect.objectContaining({ key: 'Enter', metaKey: true }));
});

test('parent_prevent_default_stops_the_editor', async () => {
	const { last } = await setup({
		onkeydown: (event: KeyboardEvent) => {
			if (event.key === 'Enter') event.preventDefault();
		}
	});
	await userEvent.keyboard('kept{Enter}');
	expect(last()).toBe('kept');
});

test('unhandled_enter_starts_a_new_paragraph', async () => {
	const { last } = await setup();
	await userEvent.keyboard('a{Enter}b');
	expect(last()).toBe('a\n\nb');
});

test('outside_value_change_replaces_the_document', async () => {
	const { screen, box, last } = await setup({ value: 'start **here**' });
	await expect.element(box.getByText('here')).toHaveProperty('tagName', 'STRONG');
	await screen.rerender({ value: '' });
	await expect.element(box).toHaveTextContent('');
	await userEvent.keyboard('next');
	expect(last()).toBe('next');
	await screen.rerender({ value: '- a' });
	expect(box.element().querySelectorAll('li')).toHaveLength(1);
});

test('maxlength_refuses_edits_past_the_limit', async () => {
	const { box, last } = await setup({ maxlength: 5 });
	await userEvent.keyboard('abcdefgh');
	await expect.element(box).toHaveTextContent('abcde');
	expect(last()).toBe('abcde');
});

test('placeholder_shows_only_when_empty', async () => {
	const { box } = await setup({ placeholder: 'Say something' });
	const empty = () => box.element().querySelector('.is-empty');
	expect(empty()?.getAttribute('data-placeholder')).toBe('Say something');
	await userEvent.keyboard('x');
	expect(empty()).toBeNull();
});

test('disabled_input_is_not_editable', async () => {
	const values: string[] = [];
	const screen = await render(MarkdownInput, {
		'aria-label': 'Message',
		disabled: true,
		oninput: (value: string) => values.push(value)
	});
	const box = screen.getByRole('textbox', { name: 'Message' });
	await expect.element(box).toHaveAttribute('contenteditable', 'false');
	await expect.element(box).toHaveAttribute('aria-disabled', 'true');
	await screen.rerender({ disabled: false });
	await expect.element(box).toHaveAttribute('contenteditable', 'true');
});

test('focus_before_the_editor_is_ready_still_lands', async () => {
	const screen = await render(MarkdownInput, {
		'aria-label': 'Message',
		'data-testid': 'my-input',
		class: 'min-h-10'
	});
	screen.component.focus({ preventScroll: true });
	const box = screen.getByTestId('my-input');
	await expect.element(box).toHaveFocus();
	await expect.element(box).toHaveAttribute('data-slot', 'input-group-control');
	await expect.element(box).toHaveAttribute('aria-multiline', 'true');
	await expect.element(box).toHaveClass('min-h-10');
	screen.component.blur();
	await expect.element(box).not.toHaveFocus();
});

test('image_paste_and_file_drop_bubble_to_the_parent', async () => {
	const pastes = vi.fn((event: ClipboardEvent) => event.preventDefault());
	const drops = vi.fn((event: DragEvent) => event.preventDefault());
	const { box, last } = await setup();
	box.element().parentElement!.addEventListener('paste', pastes);
	box.element().parentElement!.addEventListener('drop', drops);
	await userEvent.keyboard('x');
	const transfer = new DataTransfer();
	transfer.items.add(new File([new Uint8Array(4)], 'a.png', { type: 'image/png' }));
	box
		.element()
		.dispatchEvent(
			new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true })
		);
	expect(pastes).toHaveBeenCalledOnce();
	expect(last()).toBe('x');
	box
		.element()
		.dispatchEvent(
			new DragEvent('drop', { dataTransfer: transfer, bubbles: true, cancelable: true })
		);
	expect(drops).toHaveBeenCalledOnce();
	expect(last()).toBe('x');
	const text = new DataTransfer();
	text.setData('text/plain', '**pasted**');
	box
		.element()
		.dispatchEvent(
			new ClipboardEvent('paste', { clipboardData: text, bubbles: true, cancelable: true })
		);
	await expect.element(box.getByText('pasted')).toHaveProperty('tagName', 'STRONG');
});

test('restoring_a_math_draft_preserves_delimiters_without_emitting_oninput', async () => {
	const oninput = vi.fn();
	const screen = await render(MarkdownInput, { value: '', oninput });
	const box = screen.getByRole('textbox');
	await expect.element(box).toBeVisible();
	await screen.rerender({ value: 'Solve \\(x^2\\) and \\[a+b\\]', oninput });
	await expect.element(box).toHaveTextContent('Solve \\(x^2\\) and \\[a+b\\]');
	expect(oninput).not.toHaveBeenCalled();
	await box.click();
	await userEvent.keyboard(' now');
	expect(oninput).toHaveBeenLastCalledWith('Solve \\(x^2\\) and \\[a+b\\] now');
});

test('shift_enter_inside_a_code_block_inserts_a_newline', async () => {
	const { last } = await setup();
	await userEvent.keyboard('```js{Enter}a{Shift>}{Enter}{/Shift}b');
	expect(last()).toBe('```js\na\nb\n```');
});

test('shift_enter_in_an_empty_editor_keeps_the_draft_empty', async () => {
	const { last } = await setup();
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}');
	expect(last()).toBeUndefined();
});

test('pasting_markdown_with_a_remote_image_never_creates_an_img_element', async () => {
	const { box, last } = await setup();
	const transfer = new DataTransfer();
	transfer.setData('text/plain', 'See ![diagram](https://example.com/pixel.png "Figure 1")');
	box
		.element()
		.dispatchEvent(
			new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true })
		);
	await expect
		.element(box)
		.toHaveTextContent('See ![diagram](https://example.com/pixel.png "Figure 1")');
	expect(box.element().querySelector('img[src]')).toBeNull();
	expect(last()).toBe('See ![diagram](https://example.com/pixel.png "Figure 1")');
});

test('restoring_indented_code_and_unclosed_fences_keeps_backslashes_intact', async () => {
	const oninput = vi.fn();
	const screen = await render(MarkdownInput, { value: '', oninput });
	const box = screen.getByRole('textbox');
	await expect.element(box).toBeVisible();
	await screen.rerender({ value: '    /\\[abc\\]/', oninput });
	await expect.element(box).toHaveTextContent('/\\[abc\\]/');
	await screen.rerender({ value: '~~~\n\\(x\\)', oninput });
	await expect.element(box).toHaveTextContent('\\(x\\)');
	expect(oninput).not.toHaveBeenCalled();
});

/** A key handler that holds `owner`, standing for the page around a composer. */
const keydownHolding = (owner: object) => () => void owner;

/** Mounts a composer, types and closes it. Only a weak hold on what its handler holds stays. */
async function typeAndClose(): Promise<WeakRef<object>> {
	const owner = {};
	const page = document.body.appendChild(document.createElement('div'));
	const props = { 'aria-label': 'Message', onkeydown: keydownHolding(owner) };
	const composer = mount(MarkdownInput, { target: page, props });
	await expect.poll(() => page.querySelector('[role=textbox]')).not.toBeNull();
	page.querySelector<HTMLElement>('[role=textbox]')!.focus();
	await userEvent.keyboard('hello');
	expect(page.textContent).toContain('hello');
	await unmount(composer);
	page.remove();
	return new WeakRef(owner);
}

test('a_closed_composer_does_not_keep_its_handlers_owner', async () => {
	const closed = await typeAndClose();
	await expect
		.poll(async () => {
			await cdp().send('HeapProfiler.collectGarbage');
			return closed.deref() === undefined;
		})
		.toBe(true);
});
