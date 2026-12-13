import { expect, test } from 'vitest';
import { render } from 'vitest-browser-svelte';
import ReferenceCard from './reference-card.svelte';
import ReferenceChips from './reference-chips.svelte';
import { quoteCount, sameReference } from './reference.js';

test('a_tutor_quote_card_is_titled_tutor_quote_with_the_passage', async () => {
	const screen = await render(ReferenceCard, {
		reference: { entry_id: 'tutor-1', quote: 'Priors update.' }
	});
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	expect(screen.getByTestId('message-reference').element().textContent).toContain('Tutor quote');
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	expect(screen.getByTestId('message-reference').element().textContent).toContain('Priors update.');
});

test('a_file_card_keeps_the_file_name_page_and_quote', async () => {
	const screen = await render(ReferenceCard, {
		reference: { path: '/n/a.pdf', name: 'a.pdf', page: 2, quote: 'Entropy' }
	});
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	expect(screen.getByTestId('message-reference').element().textContent).toContain('a.pdf');
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	expect(screen.getByTestId('message-reference').element().textContent).toContain('p. 2');
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	expect(screen.getByTestId('message-reference').element().textContent).toContain('Entropy');
});

test('chips_for_both_kinds_render_nothing_without_references', async () => {
	const screen = await render(ReferenceChips, {
		references: [],
		testid: 'chips',
		onremove: () => {}
	});
	await expect.element(screen.getByTestId('chips')).not.toBeInTheDocument();
});

test('identical_quotes_are_the_same_reference_and_the_two_kinds_never_are', () => {
	const lesson = { entry_id: 'e', quote: 'q' };
	expect(sameReference(lesson, { ...lesson })).toBe(true);
	expect(sameReference(lesson, { ...lesson, entry_id: 'f' })).toBe(false);
	expect(sameReference(lesson, { path: '/a', name: 'a', page: null, quote: 'q' })).toBe(false);
	expect(quoteCount(1)).toBe('1 quote');
	expect(quoteCount(3)).toBe('3 quotes');
});
