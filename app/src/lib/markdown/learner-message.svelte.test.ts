import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import LearnerMessage from './learner-message.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getImage: vi.fn()
}));
const sent: api.UserImage = { sha256: 'c'.repeat(64), extension: 'png', width: 40, height: 30 };
beforeEach(() => {
	vi.mocked(api.getImage)
		.mockReset()
		.mockResolvedValue(new Blob([new Uint8Array(4)], { type: 'image/png' }));
});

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

test('sent_thumbnails_load_through_the_authenticated_client_and_open_the_zoom_dialog', async () => {
	const screen = await render(LearnerMessage, { content: 'Look', images: [sent, sent] });
	await expect.element(screen.getByTestId('message-image').first()).toBeVisible();
	expect(api.getImage).toHaveBeenCalledWith('c'.repeat(64), 'png', expect.any(AbortSignal));
	expect(screen.getByTestId('message-image').first().element().querySelector('img')?.src).toMatch(
		/^blob:/
	);
	await screen.getByTestId('message-image').first().click();
	await expect.element(screen.getByTestId('zoom-close')).toBeVisible();
	await expect.element(screen.getByAltText('Zoomed view')).toBeVisible();
});

test('a_thumbnail_that_cannot_load_shows_a_placeholder', async () => {
	vi.mocked(api.getImage).mockRejectedValue(new Error('gone'));
	const screen = await render(LearnerMessage, { content: 'Look', images: [sent] });
	await expect
		.element(screen.getByTestId('message-image-pending'))
		.toHaveAttribute('title', 'Image could not be loaded');
});

test('an_image_only_message_has_no_empty_bubble_and_no_copy_button', async () => {
	const screen = await render(LearnerMessage, { content: '', images: [sent] });
	await expect.element(screen.getByTestId('message-image')).toBeVisible();
	await expect
		.element(screen.getByRole('button', { name: 'Copy your message' }))
		.not.toBeInTheDocument();
	expect(screen.container.querySelector('[data-slot="bubble"]')).toBeNull();
});

test('a_message_with_text_and_images_keeps_its_bubble_and_copy_button', async () => {
	const screen = await render(LearnerMessage, { content: 'Why is this?', images: [sent] });
	await expect.element(screen.getByText('Why is this?')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Copy your message' })).toBeVisible();
});

test('rerendering_with_a_fresh_image_object_of_the_same_hash_does_not_refetch', async () => {
	const screen = await render(LearnerMessage, { content: 'Look', images: [{ ...sent }] });
	await expect.element(screen.getByTestId('message-image')).toBeVisible();
	await screen.rerender({ content: 'Look again', images: [{ ...sent }] });
	await expect.element(screen.getByText('Look again')).toBeVisible();
	expect(api.getImage).toHaveBeenCalledTimes(1);
});
