import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import LearnerMessage from './learner-message.svelte';

const reference = {
	path: '/n/lecture4.pdf',
	name: 'lecture4.pdf',
	page: 12,
	quote: 'Entropy grows'
};

test('desktop_citation_cards_are_buttons_that_open_the_reference', async () => {
	const open = vi.fn();
	const screen = await render(LearnerMessage, {
		content: 'Why?',
		references: [reference],
		onopenreference: open
	});
	const card = screen.getByRole('button', { name: /lecture4\.pdf/ });
	expect(card.element().textContent).toContain('p. 12');
	expect(card.element().textContent).toContain('Entropy grows');
	await card.click();
	expect(open).toHaveBeenCalledWith(reference);
});

test('remote_citation_cards_are_read_only', async () => {
	const screen = await render(LearnerMessage, { content: 'Why?', references: [reference] });
	expect(screen.getByTestId('message-reference').element().textContent).toContain('lecture4.pdf');
	await expect
		.element(screen.getByRole('button', { name: /lecture4\.pdf/ }))
		.not.toBeInTheDocument();
});
