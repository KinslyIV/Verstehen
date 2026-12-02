import { afterEach, expect, test } from 'vitest';
import {
	MAX_REFERENCE_QUOTE_CHARS,
	fileSelection,
	quoteTooLong,
	referenceOf,
	sideQuote
} from './file-selection.js';

let root: HTMLElement;
afterEach(() => {
	window.getSelection()?.removeAllRanges();
	root?.remove();
});

function mount(html: string): HTMLElement {
	root = document.createElement('div');
	root.innerHTML = html;
	document.body.append(root);
	return root;
}

function select(from: Text, to: Text = from) {
	window.getSelection()!.setBaseAndExtent(from, 0, to, to.length);
}

test('a_pdf_selection_reports_the_page_it_starts_on', () => {
	const viewport = mount(
		'<div data-page-number="7"><div class="textLayer"><span>Some  text </span></div></div><div data-page-number="8"><div class="textLayer"><span>More</span></div></div>'
	);
	const [first, second] = viewport.querySelectorAll('span');
	select(first!.firstChild as Text, second!.firstChild as Text);
	const found = fileSelection(window.getSelection(), viewport, 'pdf');
	expect(found?.page).toBe(7);
	expect(found?.text).toContain('Some');
});

test('a_pdf_selection_spilling_past_the_text_layer_is_clipped_to_its_text', () => {
	const viewport = mount(
		'<div data-page-number="2"><div class="textLayer"><span>First line</span><br role="presentation"><span>Second line</span></div><div class="endOfContent"></div></div><p>Footer</p>'
	);
	const [first] = viewport.querySelectorAll('.textLayer span');
	const footer = viewport.querySelector('p')!.firstChild as Text;
	window.getSelection()!.setBaseAndExtent(first!.firstChild!, 0, footer, 0);
	const found = fileSelection(window.getSelection(), viewport, 'pdf');
	expect(found?.text).toBe('First line\nSecond line');
	expect(found?.page).toBe(2);
});

test('a_pdf_selection_across_pages_separates_the_pages_with_a_line_break', () => {
	const viewport = mount(
		'<div data-page-number="1"><div class="textLayer"><span>End of one</span></div></div><div data-page-number="2"><div class="textLayer"><span>Start of two</span></div></div>'
	);
	const [first, second] = viewport.querySelectorAll('span');
	select(first!.firstChild as Text, second!.firstChild as Text);
	expect(fileSelection(window.getSelection(), viewport, 'pdf')?.text).toBe(
		'End of one\nStart of two'
	);
});

test('stacked_pdf_spans_break_the_line_but_kerned_spans_on_one_line_stay_joined', () => {
	const stacked = mount(
		'<div data-page-number="1"><div class="textLayer"><span style="position:absolute;top:0;height:10px">upper</span><span style="position:absolute;top:30px;height:10px">lower</span></div></div>'
	);
	let [first, second] = stacked.querySelectorAll('span');
	select(first!.firstChild as Text, second!.firstChild as Text);
	expect(fileSelection(window.getSelection(), stacked, 'pdf')?.text).toBe('upper\nlower');
	root.remove();
	const kerned = mount(
		'<div data-page-number="1"><div class="textLayer"><span style="position:absolute;top:0;left:0;height:10px">fi</span><span style="position:absolute;top:0;left:12px;height:10px">nd</span></div></div>'
	);
	[first, second] = kerned.querySelectorAll('span');
	select(first!.firstChild as Text, second!.firstChild as Text);
	expect(fileSelection(window.getSelection(), kerned, 'pdf')?.text).toBe('find');
});

test('a_pdf_selection_starting_outside_the_text_layer_is_ignored', () => {
	const viewport = mount(
		'<p>Footer</p><div data-page-number="1"><div class="textLayer"><span>Line</span></div></div>'
	);
	const line = viewport.querySelector('span')!.firstChild as Text;
	window.getSelection()!.setBaseAndExtent(viewport.querySelector('p')!.firstChild!, 0, line, 4);
	expect(fileSelection(window.getSelection(), viewport, 'pdf')).toBeUndefined();
});

test('a_markdown_selection_keeps_formulas_as_tex', () => {
	const viewport = mount(
		'<p>Take <span class="katex"><span class="katex-mathml"><math><semantics><mi>x</mi><annotation encoding="application/x-tex">x^2</annotation></semantics></math></span></span> now</p>'
	);
	const p = viewport.querySelector('p')!;
	window.getSelection()!.setBaseAndExtent(p, 0, p, p.childNodes.length);
	expect(fileSelection(window.getSelection(), viewport, 'markdown')).toMatchObject({
		text: 'Take $x^2$ now',
		page: null
	});
});

test('selections_outside_the_viewport_or_inside_buttons_are_ignored', () => {
	const viewport = mount('<p>Inside</p><button>Label</button>');
	const outside = document.createElement('p');
	outside.textContent = 'Outside';
	document.body.append(outside);
	select(outside.firstChild as Text, viewport.querySelector('p')!.firstChild as Text);
	expect(fileSelection(window.getSelection(), viewport, 'code')).toBeUndefined();
	select(viewport.querySelector('button')!.firstChild as Text);
	expect(fileSelection(window.getSelection(), viewport, 'code')).toBeUndefined();
	outside.remove();
});

test('quotes_longer_than_four_thousand_utf16_units_are_too_long', () => {
	expect(quoteTooLong('a'.repeat(MAX_REFERENCE_QUOTE_CHARS))).toBe(false);
	expect(quoteTooLong('a'.repeat(MAX_REFERENCE_QUOTE_CHARS + 1))).toBe(true);
	expect(quoteTooLong('😀'.repeat(2_001))).toBe(true);
});

test('side_chat_quotes_name_the_source_and_stay_within_the_limit', () => {
	expect(sideQuote('lecture4.pdf', 12, 'Entropy')).toBe('[lecture4.pdf · p. 12]\nEntropy');
	expect(sideQuote('notes.md', null, 'Entropy')).toBe('[notes.md]\nEntropy');
	expect(sideQuote('notes.md', null, 'a'.repeat(MAX_REFERENCE_QUOTE_CHARS)).length).toBe(
		MAX_REFERENCE_QUOTE_CHARS
	);
});

test('a_reference_carries_path_name_page_and_quote', () => {
	expect(referenceOf('/a/b.pdf', 'b.pdf', { text: 'q', page: 3 })).toEqual({
		path: '/a/b.pdf',
		name: 'b.pdf',
		page: 3,
		quote: 'q'
	});
});

test('a_rotated_pdf_page_breaks_lines_along_the_horizontal_axis', () => {
	const span = (left: number, top: number, text: string) =>
		`<span style="position:absolute;left:${left}px;top:${top}px;width:10px;height:30px">${text}</span>`;
	const viewport = mount(
		`<div data-page-number="1"><div class="textLayer" data-main-rotation="90">${span(40, 10, 'fi')}${span(40, 50, 'nd')}${span(80, 10, 'next')}</div></div>`
	);
	const spans = viewport.querySelectorAll('span');
	select(spans[0]!.firstChild as Text, spans[2]!.firstChild as Text);
	expect(fileSelection(window.getSelection(), viewport, 'pdf')?.text).toBe('find\nnext');
});

test('a_multiline_code_selection_keeps_lines_and_leaves_out_line_numbers', () => {
	const line = (n: number, text: string) =>
		`<span class="code-line"><span data-line-number>${n}</span><span>${text}</span></span>`;
	const viewport = mount(
		`<pre><code>${line(1, 'let a = 1;')}${line(2, 'let b = 2;')}${line(3, 'end')}</code></pre>`
	);
	const texts = [...viewport.querySelectorAll('.code-line > span:last-child')].map(
		(node) => node.firstChild as Text
	);
	select(texts[0]!, texts[1]!);
	expect(fileSelection(window.getSelection(), viewport, 'code')?.text).toBe(
		'let a = 1;\nlet b = 2;'
	);
	select(texts[1]!);
	expect(fileSelection(window.getSelection(), viewport, 'code')?.text).toBe('let b = 2;');
});
