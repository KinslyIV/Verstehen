import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import type { RewindPreview } from '#lib/api/client.js';
import { rewindPreview } from './revert-fixtures.js';
import RevertDialog from './revert-dialog.svelte';

const first = rewindPreview({ version: 'v1', messages: 2, side_threads: 1, stops_reply: true });

async function open(revert = vi.fn<(v: string, id: string) => Promise<RewindPreview | null>>()) {
	const onclose = vi.fn();
	const props = {
		preview: async () => first,
		revert,
		onclose,
		unsent: ['Your unsent message (text, 2 images)']
	};
	return { screen: await render(RevertDialog, props), revert, onclose };
}

test('the_confirmation_lists_what_is_lost_and_what_stays', async () => {
	const { screen } = await open();
	const losses = screen.getByTestId('revert-losses');
	await expect.element(losses).toMatchTextContent(/2 messages/);
	await expect.element(losses).toMatchTextContent(/1 side thread/);
	await expect.element(losses).toMatchTextContent(/The reply being written/);
	await expect.element(losses).toMatchTextContent(/Your unsent message \(text, 2 images\)/);
	await expect.element(screen.getByText(/replacing anything unsent there/)).toBeVisible();
	await expect.element(screen.getByText(/deleted permanently/)).toBeVisible();
	await expect.element(screen.getByText(/in your graph stays/)).toBeVisible();
});

test('cancel_reverts_nothing', async () => {
	const { screen, revert, onclose } = await open();
	await screen.getByRole('button', { name: 'Cancel' }).click();
	expect(onclose).toHaveBeenCalledExactlyOnceWith(false);
	expect(revert).not.toHaveBeenCalled();
});

test('a_changed_history_shows_the_new_losses_and_needs_a_second_confirmation', async () => {
	const revert = vi
		.fn<(v: string, id: string) => Promise<RewindPreview | null>>()
		.mockResolvedValueOnce(rewindPreview({ version: 'v2', messages: 5 }))
		.mockResolvedValueOnce(null);
	const { screen, onclose } = await open(revert);
	const confirm = screen.getByRole('button', { name: 'Revert', exact: true });
	await confirm.click();
	await expect.element(screen.getByText(/nothing was deleted/)).toBeVisible();
	await expect.element(screen.getByTestId('revert-losses')).toMatchTextContent(/5 messages/);
	expect(onclose).not.toHaveBeenCalled();
	await confirm.click();
	await vi.waitFor(() => expect(onclose).toHaveBeenCalledExactlyOnceWith(true));
	expect(revert.mock.calls.map(([version]) => version)).toEqual(['v1', 'v2']);
	expect(revert.mock.calls[0]![1]).toBe(revert.mock.calls[1]![1]);
});

test('a_failed_revert_stays_open_with_its_error', async () => {
	const { screen, onclose } = await open(vi.fn().mockRejectedValue(new Error('Server is gone')));
	await screen.getByRole('button', { name: 'Revert', exact: true }).click();
	await expect.element(screen.getByText('Server is gone')).toBeVisible();
	expect(onclose).not.toHaveBeenCalled();
});
