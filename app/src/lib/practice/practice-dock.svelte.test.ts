import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import type { Reference } from '#lib/api/client.js';
import PracticeDock from './practice-dock.svelte';

afterEach(() => document.body.replaceChildren());

const quote: Reference = { entry_id: 'tutor-1', quote: 'Power rule' };
const dockProps = (extra = {}) => ({
	statement: 'Differentiate $x^2$.',
	expanded: true,
	busy: false,
	modelMenuOpen: false,
	onexpand: () => {},
	onsubmit: () => {},
	onstop: () => {},
	references: [quote],
	...extra
});

test('quotes_show_as_chips_beside_the_thinking_and_can_be_removed', async () => {
	const remove = vi.fn();
	const screen = await render(PracticeDock, dockProps({ onremovereference: remove }));
	await expect.element(screen.getByTestId('dock-references')).toBeVisible();
	expect(screen.getByTestId('dock-references').element().textContent).toContain('Power rule');
	await screen.getByRole('button', { name: 'Remove reference Tutor quote' }).click();
	expect(remove).toHaveBeenCalledWith(0);
});

test('quotes_alone_never_enable_submitting_thinking', async () => {
	const screen = await render(PracticeDock, dockProps());
	await expect.element(screen.getByRole('button', { name: 'Submit thinking' })).toBeDisabled();
});

test('a_collapsed_problem_counts_its_quotes_and_a_new_quote_focuses_the_open_field', async () => {
	const closed = await render(PracticeDock, dockProps({ expanded: false }));
	await expect.element(closed.getByTestId('dock-quote-count')).toBeVisible();
	expect(closed.getByTestId('dock-quote-count').element().textContent).toContain('1 quote');
	document.body.replaceChildren();
	const screen = await render(PracticeDock, dockProps({ focusToken: 0 }));
	const field = screen.getByRole('textbox', { name: 'Your thinking' });
	await expect.element(field).not.toHaveFocus();
	await screen.rerender(dockProps({ focusToken: 1 }));
	await expect.element(field).toHaveFocus();
});

test('the_problem_statement_is_quotable_as_the_message_that_posed_it', async () => {
	await render(PracticeDock, dockProps({ entryId: 'posed' }));
	const source = document.querySelector('[data-source-entry-id="posed"]')!;
	expect(source.textContent).toContain('Differentiate');
	expect(source.textContent).not.toContain('Problem');
});

test('collapse_button_calls_oncollapse_when_provided', async () => {
	const collapse = vi.fn();
	const screen = await render(PracticeDock, dockProps({ oncollapse: collapse }));
	await screen.getByRole('button', { name: 'Collapse problem' }).click();
	expect(collapse).toHaveBeenCalledOnce();
});

test('hint_and_more_menu_actions_fire_with_empty_draft_while_ask_requires_text', async () => {
	const onaction = vi.fn();
	const screen = await render(PracticeDock, dockProps({ references: [], thinking: '', onaction }));
	await expect.element(screen.getByTestId('practice-action-ask')).toBeDisabled();
	await expect.element(screen.getByTestId('practice-action-hint')).toBeEnabled();
	await screen.getByTestId('practice-action-hint').click();
	expect(onaction).toHaveBeenCalledWith('hint');

	await screen.getByTestId('practice-action-more').click();
	await screen.getByTestId('practice-action-step-down').click();
	expect(onaction).toHaveBeenCalledWith('step-down');

	await screen.getByTestId('practice-action-more').click();
	await screen.getByTestId('practice-action-show-solution').click();
	expect(onaction).toHaveBeenCalledWith('show-solution');

	await screen.getByTestId('practice-action-more').click();
	await screen.getByTestId('practice-action-flag-bad').click();
	expect(onaction).toHaveBeenCalledWith('flag-bad');

	await screen.getByRole('textbox', { name: 'Your thinking' }).fill('Does x mean real?');
	await expect.element(screen.getByTestId('practice-action-ask')).toBeEnabled();
	await screen.getByTestId('practice-action-ask').click();
	expect(onaction).toHaveBeenCalledWith('ask');
});
