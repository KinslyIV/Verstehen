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
		'<div data-page-number="7"><span>Some  text </span></div><div data-page-number="8"><span>More</span></div>'
	);
	const [first, second] = viewport.querySelectorAll('span');
	select(first!.firstChild as Text, second!.firstChild as Text);
	const found = fileSelection(window.getSelection(), viewport, 'pdf');
	expect(found?.page).toBe(7);
	expect(found?.text).toContain('Some');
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
