import { expect, test } from 'vitest';
import { render } from 'vitest-browser-svelte';
import Assistant from '#lib/markdown/assistant-message.svelte';
import { copyMarkdownSelection, selectedText } from './selection.js';

function textNode(container: Element, text: string): Text {
	const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
	for (let node = walker.nextNode(); node; node = walker.nextNode())
		if ((node as Text).data.includes(text)) return node as Text;
	throw new Error(`No text node with ${text}`);
}

/** Select from the start of `from` to the end of `to`, as a learner's drag would. */
function select(container: Element, from: string, to: string): Range {
	const start = textNode(container, from);
	const end = textNode(container, to);
	const range = document.createRange();
	range.setStart(start, start.data.indexOf(from));
	range.setEnd(end, end.data.indexOf(to) + to.length);
	return range;
}

async function rendered(content: string) {
	const screen = await render(Assistant, { content });
	await expect.poll(() => screen.container.querySelector('.markdown')).toBeTruthy();
	return screen.container;
}

test('a_selection_inside_one_paragraph_stays_plain_text', async () => {
	const container = await rendered('Priors update with evidence.');
	expect(selectedText(select(container, 'update', 'with'))).toBe('update with');
});

test('a_selection_across_formatted_prose_keeps_its_markdown', async () => {
	const container = await rendered(
		'## Rates of change\n\nThe **slope** is *local*, not ~~global~~; see `f(x)` and [the guide](https://example.com/guide).\n\nNext paragraph.'
	);
	expect(selectedText(select(container, 'Rates', 'Next'))).toBe(
		'## Rates of change\n\nThe **slope** is *local*, not ~~global~~; see `f(x)` and [the guide](https://example.com/guide).\n\nNext'
	);
});

test('a_partial_selection_keeps_the_formatting_around_it', async () => {
	const container = await rendered('The **slope at a point** matters.');
	expect(selectedText(select(container, 'at a', 'matters'))).toBe('**at a point** matters');
});

test('lists_blockquotes_alerts_and_tasks_keep_their_structure', async () => {
	const container = await rendered(
		'3. Third\n4. Fourth\n   - nested\n\n> Quoted *idea*\n\n> [!NOTE]\n> Explain it.\n\n- [x] Done\n- [ ] Open'
	);
	expect(selectedText(select(container, 'Fourth', 'Open'))).toBe(
		'4. Fourth\n   - nested\n\n> Quoted *idea*\n\n> [!NOTE]\n> Explain it.\n\n- [x] Done\n- [ ] Open'
	);
});

test('formulas_read_as_tex_with_inline_and_display_delimiters', async () => {
	const container = await rendered('Take $x^2$ here.\n\n$$\n\\int_0^1 x\\,dx\n$$\n\nAfter.');
	expect(selectedText(select(container, 'Take', 'After'))).toBe(
		'Take $x^2$ here.\n\n$$\n\\int_0^1 x\\,dx\n$$\n\nAfter'
	);
});

test('touching_a_table_quotes_the_whole_table_as_gfm', async () => {
	const container = await rendered(
		'Before.\n\n| Idea | Example |\n| :--- | --- |\n| **Rate** | $2x$ |\n\nAfter.'
	);
	const table = '| Idea | Example |\n| :--- | --- |\n| **Rate** | $2x$ |';
	expect(selectedText(select(container, 'Rat', 'Rat'))).toBe(table);
	expect(selectedText(select(container, 'Before', 'Idea'))).toBe(`Before.\n\n${table}`);
});

test('code_blocks_quote_as_fences_without_line_numbers_or_the_header', async () => {
	const container = await rendered('Look:\n\n```js\nconst a = 1;\nconst b = 2;\nconst c = 3;\n```');
	await expect.poll(() => container.querySelectorAll('.code-line').length).toBe(3);
	expect(selectedText(select(container, 'Look', 'const b'))).toBe(
		'Look:\n\n```js\nconst a = 1;\nconst b\n```'
	);
	expect(selectedText(select(container, 'b = 2', 'b = 2'))).toBe('```js\nb = 2\n```');
});

test('touching_a_mermaid_diagram_quotes_its_fenced_source', async () => {
	const container = await rendered(
		'Flow:\n\n```mermaid\ngraph LR\n  A[Observe] --> B[Explain]\n```'
	);
	await expect.poll(() => container.querySelector('[data-testid="md-mermaid"] svg')).toBeTruthy();
	expect(selectedText(select(container, 'Flow', 'Observe'))).toBe(
		'Flow:\n\n```mermaid\ngraph LR\n  A[Observe] --> B[Explain]\n```'
	);
});

test('reconstructed_links_and_inline_code_read_back_intact', async () => {
	const source =
		'See [i\\]](https://example.com/a) and [C:\\\\](https://example.com/win) and [\\*args\\* &amp;nbsp;](https://example.com/cli) and [paren](<https://example.com/f(x)>) and `  x  ` end.';
	const container = await rendered(source);
	const markdown = selectedText(select(container, 'See', 'end'));
	expect(markdown).toBe(
		'See [i&#93;](https://example.com/a) and [C:&#92;](https://example.com/win) and [\\*args\\* &amp;nbsp;](https://example.com/cli) and [paren](<https://example.com/f(x)>) and `  x  ` end'
	);
	const copy = await rendered(markdown);
	const links = [...copy.querySelectorAll('a')].map((a) => [a.textContent, a.getAttribute('href')]);
	expect(links).toEqual([
		['i]', 'https://example.com/a'],
		['C:\\', 'https://example.com/win'],
		['*args* &nbsp;', 'https://example.com/cli'],
		['paren', 'https://example.com/f(x)']
	]);
	expect(copy.querySelector('a em')).toBeNull();
	expect(copy.querySelector('code')?.textContent).toBe(' x ');
});

function copyRange(range: Range, target: EventTarget = document.body, preventFirst = false) {
	const selection = window.getSelection()!;
	selection.removeAllRanges();
	selection.addRange(range);
	const clipboardData = new DataTransfer();
	const event = new ClipboardEvent('copy', { clipboardData, cancelable: true, bubbles: true });
	if (preventFirst) event.preventDefault();
	const onCopy = (e: ClipboardEvent) => copyMarkdownSelection(e);
	document.addEventListener('copy', onCopy);
	try {
		target.dispatchEvent(event);
	} finally {
		document.removeEventListener('copy', onCopy);
		selection.removeAllRanges();
	}
	return { prevented: event.defaultPrevented, text: clipboardData.getData('text/plain') };
}

test('copying_rendered_markdown_writes_reconstructed_markdown_to_clipboard', async () => {
	const container = await rendered('The **slope** of $x^2$ is *local*.');
	const result = copyRange(select(container, 'The', 'local'));
	expect(result).toEqual({ prevented: true, text: 'The **slope** of $x^2$ is *local*' });
	expect(copyRange(select(container, 'The', 'local'), document.body, true)).toEqual({
		prevented: true,
		text: ''
	});
});

test('a_selection_survives_when_its_streaming_block_settles', async () => {
	const screen = await render(Assistant, { content: 'The **slope** changes.' });
	const range = select(screen.container, 'slope', 'slope');
	const text = range.startContainer;
	const selection = window.getSelection()!;
	selection.removeAllRanges();
	selection.addRange(range);
	try {
		await screen.rerender({ streaming: false });
		expect(selection.getRangeAt(0).startContainer).toBe(text);
		expect(selectedText(selection.getRangeAt(0))).toBe('**slope**');
	} finally {
		selection.removeAllRanges();
	}
});

test('settled_prose_selects_and_copies_formatted_markdown', async () => {
	const { container } = await render(Assistant, {
		content: 'The **slope at a point** of $x^2$ matters.',
		streaming: false
	});
	const range = select(container, 'at a', 'matters');
	const markdown = '**at a point** of $x^2$ matters';
	expect(selectedText(range)).toBe(markdown);
	expect(copyRange(range)).toEqual({ prevented: true, text: markdown });
});

test('copying_inside_one_code_block_writes_plain_code_without_fences_or_line_numbers', async () => {
	const container = await rendered('Look:\n\n```js\nconst a = 1;\nconst b = 2;\n```\n\nAfter.');
	await expect.poll(() => container.querySelectorAll('.code-line').length).toBe(2);
	expect(copyRange(select(container, 'const a', 'b = 2'))).toEqual({
		prevented: true,
		text: 'const a = 1;\nconst b = 2'
	});
	const spill = document.createRange();
	const start = textNode(container, 'const b');
	const after = textNode(container, 'After');
	spill.setStart(start, 0);
	spill.setEnd(after, 0);
	expect(copyRange(spill)).toEqual({ prevented: true, text: 'const b = 2;' });
	expect(copyRange(select(container, 'Look', 'b = 2'))).toEqual({
		prevented: true,
		text: 'Look:\n\n```js\nconst a = 1;\nconst b = 2\n```'
	});
});

test('copying_one_table_cell_writes_cell_markdown_while_crossing_cells_writes_the_gfm_table', async () => {
	const container = await rendered('| Idea | Example |\n| :--- | --- |\n| **Rate** | $2x$ |');
	expect(copyRange(select(container, 'Rat', 'Rat'))).toEqual({
		prevented: true,
		text: '**Rat**'
	});
	expect(copyRange(select(container, 'Rate', '2x'))).toEqual({
		prevented: true,
		text: '| Idea | Example |\n| :--- | --- |\n| **Rate** | $2x$ |'
	});
});

test('copying_outside_markdown_or_in_editable_elements_uses_browser_default', () => {
	const plain = document.createElement('p');
	plain.textContent = 'Ordinary UI text';
	const editable = document.createElement('div');
	editable.contentEditable = 'true';
	editable.innerHTML = '<div class="markdown"><p><strong>Edited</strong></p></div>';
	document.body.append(plain, editable);
	try {
		expect(copyRange(select(plain, 'Ordinary', 'text'), plain).prevented).toBe(false);
		expect(copyRange(select(editable, 'Edited', 'Edited'), editable).prevented).toBe(false);
		expect(copyRange(select(editable, 'Edited', 'Edited'), document.body).prevented).toBe(false);
	} finally {
		plain.remove();
		editable.remove();
	}
});
