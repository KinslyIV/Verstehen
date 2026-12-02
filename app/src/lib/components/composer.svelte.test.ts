import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { userEvent } from 'vitest/browser';
import Composer from './composer.svelte';
test('enter_sends_but_shift_enter_keeps_a_newline', async () => {
	const send = vi.fn();
	const screen = await render(Composer, { onsend: send });
	await screen.getByRole('textbox').fill('Algebra');
	await userEvent.keyboard('{Shift>}{Enter}{/Shift}');
	expect(send).not.toHaveBeenCalled();
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledOnce();
});
test('running_turn_exposes_stop_instead_of_send', async () => {
	const stop = vi.fn();
	const screen = await render(Composer, { busy: true, onsend: vi.fn(), onstop: stop });
	await screen.getByRole('button', { name: 'Stop', exact: true }).click();
	expect(stop).toHaveBeenCalledOnce();
	await expect
		.element(screen.getByRole('button', { name: 'Send', exact: true }))
		.not.toBeInTheDocument();
});

test('running_turn_sends_typed_text_with_enter_or_send_and_empty_enter_stops', async () => {
	const send = vi.fn();
	const stop = vi.fn();
	const screen = await render(Composer, { busy: true, onsend: send, onstop: stop });
	await screen.getByRole('textbox').fill('Use a bike');
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledOnce();
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	expect(send).toHaveBeenCalledTimes(2);
	await screen.getByRole('textbox').fill('');
	await userEvent.keyboard('{Enter}');
	expect(stop).toHaveBeenCalledOnce();
});

test('next_problem_replaces_send_for_an_empty_draft_and_enter_sends_it', async () => {
	const next = vi.fn();
	const send = vi.fn();
	const screen = await render(Composer, { nextReady: true, onsend: send, onnext: next });
	await expect.element(screen.getByTestId('next-problem')).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Send', exact: true }))
		.not.toBeInTheDocument();
	await screen.getByRole('textbox').click();
	await userEvent.keyboard('{Enter}');
	expect(next).toHaveBeenCalledOnce();
	await screen.getByTestId('next-problem').click();
	expect(next).toHaveBeenCalledTimes(2);
	expect(send).not.toHaveBeenCalled();
});

test('typing_turns_next_problem_back_into_send_and_enter_outside_the_field_moves_on', async () => {
	const next = vi.fn();
	const send = vi.fn();
	const screen = await render(Composer, { nextReady: true, onsend: send, onnext: next });
	await userEvent.keyboard('{Enter}');
	expect(next).toHaveBeenCalledOnce();
	await screen.getByRole('textbox').fill('Why is that so?');
	await expect.element(screen.getByTestId('next-problem')).not.toBeInTheDocument();
	await userEvent.keyboard('{Enter}');
	expect(send).toHaveBeenCalledOnce();
	expect(next).toHaveBeenCalledOnce();
});

test('reference_chips_show_name_page_and_quote_and_can_be_removed', async () => {
	const remove = vi.fn();
	const screen = await render(Composer, {
		onsend: vi.fn(),
		references: [
			{ path: '/n/lecture4.pdf', name: 'lecture4.pdf', page: 12, quote: 'Entropy grows' },
			{ path: '/n/a.md', name: 'a.md', page: null, quote: null }
		],
		onremovereference: remove
	});
	const chips = screen.getByTestId('composer-references');
	expect(chips.element().textContent).toContain('lecture4.pdf');
	expect(chips.element().textContent).toContain('p. 12');
	expect(chips.element().textContent).toContain('Entropy grows');
	await screen.getByRole('button', { name: 'Remove reference a.md' }).click();
	expect(remove).toHaveBeenCalledWith(1);
});

test('a_new_focus_token_focuses_the_textarea', async () => {
	const screen = await render(Composer, { onsend: vi.fn(), focusToken: 0 });
	await expect.element(screen.getByRole('textbox')).not.toHaveFocus();
	await screen.rerender({ onsend: vi.fn(), focusToken: 1 });
	await expect.element(screen.getByRole('textbox')).toHaveFocus();
});

test('more_than_five_quotes_show_a_limit_and_block_sending', async () => {
	const send = vi.fn();
	const references = Array.from({ length: 7 }, (_, page) => ({
		path: '/n/a.pdf',
		name: 'a.pdf',
		page: page + 1,
		quote: `Quote ${page}`
	}));
	const screen = await render(Composer, { onsend: send, references });
	await screen.getByRole('textbox').fill('Explain');
	await expect
		.element(screen.getByTestId('composer-references-limit'))
		.toHaveTextContent('At most 5 quotes per message — remove 2 to send.');
	await userEvent.keyboard('{Enter}');
	expect(send).not.toHaveBeenCalled();
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
});
