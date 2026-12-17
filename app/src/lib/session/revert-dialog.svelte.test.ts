import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { ApiError, type RewindPreview } from '#lib/api/client.js';
import { rewindPreview } from './revert-fixtures.js';
import RevertDialog from './revert-dialog.svelte';

const first = rewindPreview({ version: 'v1', messages: 2, side_threads: 1, stops_reply: true });

type Revert = (v: string, id: string, extract: boolean) => Promise<RewindPreview | null>;

async function open(revert = vi.fn<Revert>(), load = async () => first) {
	const onclose = vi.fn();
	const props = {
		preview: load,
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
		.fn<Revert>()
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

const untaught = (version: string, unextracted_count: number) =>
	rewindPreview({ version, messages: 4, unextracted_count });
const extractionFailed = () =>
	new ApiError(409, 'extraction_failed', 'Nothing was deleted. The model is out of quota.');

test('extraction_is_offered_only_for_uncovered_replies_and_is_off_by_default', async () => {
	const covered = await open();
	await expect.element(covered.screen.getByTestId('revert-losses')).toBeVisible();
	await expect.element(covered.screen.getByTestId('revert-extract')).not.toBeInTheDocument();
	await covered.screen.unmount();
	const { screen, revert } = await open(vi.fn<Revert>().mockResolvedValue(null), async () =>
		untaught('v1', 2)
	);
	await expect
		.element(screen.getByTestId('revert-dialog'))
		.toMatchTextContent(/2 tutor replies are not in your/);
	await expect.element(screen.getByTestId('revert-dialog')).toMatchTextContent(/uses your plan/);
	await expect.element(screen.getByTestId('revert-extract')).not.toBeChecked();
	await screen.getByRole('button', { name: 'Revert', exact: true }).click();
	expect(revert).toHaveBeenCalledWith('v1', expect.any(String), false);
});

test('a_failed_extraction_keeps_the_dialog_and_can_be_retried_or_unchecked', async () => {
	let fail!: (error: Error) => void;
	const revert = vi
		.fn<Revert>()
		.mockReturnValueOnce(new Promise((_, reject) => (fail = reject)))
		.mockRejectedValueOnce(extractionFailed())
		.mockResolvedValueOnce(null);
	const load = vi.fn(async () => untaught('v1', 1)).mockResolvedValueOnce(untaught('v1', 3));
	const { screen, onclose } = await open(revert, load);
	const extract = screen.getByTestId('revert-extract');
	const confirm = screen.getByRole('button', { name: 'Revert', exact: true });
	await extract.click();
	await confirm.click();
	await expect.element(screen.getByRole('status')).toMatchTextContent(/Extracting knowledge/);
	await expect.element(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
	fail(extractionFailed());
	await expect.element(screen.getByRole('alert')).toMatchTextContent(/out of quota/);
	await expect
		.element(screen.getByTestId('revert-dialog'))
		.toMatchTextContent(/1 tutor reply is not in your/);
	await expect.element(extract).toBeChecked();
	await confirm.click();
	await vi.waitFor(() => expect(revert).toHaveBeenCalledTimes(2));
	await expect.element(confirm).toBeEnabled();
	expect(onclose).not.toHaveBeenCalled();
	await extract.click();
	await confirm.click();
	await vi.waitFor(() => expect(onclose).toHaveBeenCalledExactlyOnceWith(true));
	expect(revert.mock.calls.map(([, , asked]) => asked)).toEqual([true, true, false]);
});

test('a_changed_preview_withdraws_the_consent_to_extract', async () => {
	const revert = vi
		.fn<Revert>()
		.mockResolvedValueOnce(untaught('v2', 5))
		.mockRejectedValueOnce(extractionFailed());
	const load = vi.fn(async () => untaught('v3', 4)).mockResolvedValueOnce(untaught('v1', 2));
	const { screen } = await open(revert, load);
	const extract = screen.getByTestId('revert-extract');
	const confirm = screen.getByRole('button', { name: 'Revert', exact: true });
	await extract.click();
	await confirm.click();
	await expect
		.element(screen.getByTestId('revert-dialog'))
		.toMatchTextContent(/5 tutor replies are/);
	await expect.element(extract).not.toBeChecked();
	await extract.click();
	await confirm.click();
	await expect
		.element(screen.getByTestId('revert-dialog'))
		.toMatchTextContent(/4 tutor replies are/);
	await expect.element(screen.getByText(/out of quota/)).toBeVisible();
	await expect.element(screen.getByText(/nothing was deleted\. Check/)).toBeVisible();
	await expect.element(extract).not.toBeChecked();
});
