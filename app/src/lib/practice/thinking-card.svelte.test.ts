import { expect, test } from 'vitest';
import { render } from 'vitest-browser-svelte';
import ThinkingCard from './thinking-card.svelte';

test('the_thinking_card_shows_its_quotes_above_the_notes', async () => {
	const screen = await render(ThinkingCard, {
		text: 'Maybe 2x',
		references: [{ entry_id: 'tutor-1', quote: 'Power rule' }]
	});
	await expect.element(screen.getByTestId('message-reference')).toBeVisible();
	const card = screen.getByTestId('thinking-card').element().textContent!;
	expect(card.indexOf('Power rule')).toBeLessThan(card.indexOf('Maybe 2x'));
});

test('the_thinking_card_without_quotes_shows_only_the_notes', async () => {
	const screen = await render(ThinkingCard, { text: 'Maybe 2x' });
	await expect.element(screen.getByText('Maybe 2x')).toBeVisible();
	await expect.element(screen.getByTestId('message-reference')).not.toBeInTheDocument();
});
