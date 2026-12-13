import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import type { Reference } from '#lib/api/client.js';
import QuestionDock from './question-dock.svelte';
import { parseQuestionInput } from './question-input.js';
import { probeArguments } from './question-fixtures.js';

afterEach(() => document.body.replaceChildren());

const quotes: Reference[] = [
	{ entry_id: 'tutor-1', quote: 'Priors update with evidence.' },
	{ path: '/n/a.pdf', name: 'a.pdf', page: 3, quote: 'Entropy' }
];
const dockProps = (extra = {}) => ({
	question: parseQuestionInput('probe', probeArguments)!,
	expanded: true,
	busy: false,
	modelMenuOpen: false,
	onexpand: () => {},
	onstop: () => {},
	onsubmit: () => {},
	references: quotes,
	...extra
});

test('quotes_show_as_chips_in_the_answer_form_and_can_be_removed', async () => {
	const remove = vi.fn();
	const screen = await render(QuestionDock, dockProps({ onremovereference: remove }));
	const chips = screen.getByTestId('dock-references');
	await expect.element(chips).toBeVisible();
	expect(chips.element().textContent).toContain('Tutor quote');
	await expect.element(chips).toBeVisible();
	expect(chips.element().textContent).toContain('Priors update with evidence.');
	await expect.element(chips).toBeVisible();
	expect(chips.element().textContent).toContain('a.pdf');
	await screen.getByRole('button', { name: 'Remove reference Tutor quote' }).click();
	expect(remove).toHaveBeenCalledWith(0);
});

test('quotes_alone_never_enable_submitting', async () => {
	const submit = vi.fn();
	const screen = await render(QuestionDock, dockProps({ onsubmit: submit }));
	await expect.element(screen.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
});

test('before_the_reveal_the_quotes_sit_in_the_reading_thinking_field', async () => {
	const screen = await render(QuestionDock, dockProps({ requiresReveal: true, expanded: false }));
	const field = screen.getByTestId('reading-thinking-field');
	await expect.element(field.getByTestId('dock-references')).toBeVisible();
	expect(screen.container.querySelectorAll('[data-testid="dock-references"]')).toHaveLength(1);
});

test('a_collapsed_dock_counts_its_quotes_and_does_not_open', async () => {
	const expand = vi.fn();
	const screen = await render(QuestionDock, dockProps({ expanded: false, onexpand: expand }));
	await expect.element(screen.getByTestId('dock-quote-count')).toBeVisible();
	expect(screen.getByTestId('dock-quote-count').element().textContent).toContain('2 quotes');
	expect(expand).not.toHaveBeenCalled();
	await screen.rerender(dockProps({ expanded: false, references: [quotes[0]!] }));
	await expect.element(screen.getByTestId('dock-quote-count')).toBeVisible();
	expect(screen.getByTestId('dock-quote-count').element().textContent).toContain('1 quote');
});

test('adding_a_quote_focuses_the_visible_field_but_mounting_does_not', async () => {
	const screen = await render(QuestionDock, dockProps({ focusToken: 4 }));
	const thinking = screen.getByRole('textbox', { name: 'Your thinking' });
	await expect.element(thinking).not.toHaveFocus();
	await screen.rerender(dockProps({ focusToken: 5 }));
	await expect.element(thinking).toHaveFocus();
});

test('a_text_question_focuses_its_answer_field', async () => {
	const props = dockProps({
		question: parseQuestionInput('recall', { question: 'Why?', correctAnswer: 'Because' })!,
		focusToken: 0
	});
	const screen = await render(QuestionDock, props);
	await screen.rerender({ ...props, focusToken: 1 });
	await expect.element(screen.getByRole('textbox', { name: 'Your answer' })).toHaveFocus();
});
