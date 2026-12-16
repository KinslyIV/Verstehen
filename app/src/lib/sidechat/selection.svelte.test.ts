import { expect, test } from 'vitest';
import { render } from 'vitest-browser-svelte';
import Assistant from '#lib/markdown/assistant-message.svelte';
import { selectedText } from './selection.js';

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
