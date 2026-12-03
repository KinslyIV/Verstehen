import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { testCatalog, testSettings } from '#lib/models/test-fixtures.js';
import { readOpening } from '#lib/session/opening.js';
import NewSession from './new-session.svelte';

const url = vi.hoisted(() => ({ current: undefined as URL | undefined }));
vi.mock('$app/state', async () => {
	const { SvelteURL } = await import('svelte/reactivity');
	url.current = new SvelteURL('http://localhost/session/new?folder=folder_gone');
	return {
		page: {
			get url() {
				return url.current;
			}
		}
	};
});
vi.mock('$app/navigation', () => ({
	goto: vi.fn(async (href: string) => {
		(url.current as URL).search = new URL(href, 'http://localhost').search;
	})
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getModels: vi.fn(),
	refreshModels: vi.fn(),
	getSettings: vi.fn(),
	createSession: vi.fn(),
	pickSessionFolder: vi.fn(),
	pickSessionFiles: vi.fn(),
	uploadImage: vi.fn()
}));

beforeEach(() => {
	vi.clearAllMocks();
	models.reset();
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	vi.mocked(api.getSettings).mockResolvedValue(structuredClone(testSettings));
});

test('a_deleted_destination_folder_is_reported_and_dropped_so_the_next_send_starts_at_the_root', async () => {
	vi.mocked(api.createSession).mockRejectedValueOnce(
		new api.ApiError(400, undefined, 'Folder no longer exists.')
	);
	vi.mocked(api.createSession).mockResolvedValueOnce({ id: 'session_1' } as never);
	const screen = await render(NewSession);
	await screen.getByRole('textbox').fill('Keep this draft');
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await expect.element(screen.getByRole('alert')).toMatchTextContent(/^Folder no longer exists\./);
	await expect.element(screen.getByRole('textbox')).toHaveValue('Keep this draft');
	expect((url.current as URL).searchParams.has('folder')).toBe(false);
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await expect.poll(() => vi.mocked(api.createSession).mock.calls.length).toBe(2);
	expect(vi.mocked(api.createSession).mock.calls[0][4]).toBe('folder_gone');
	expect(vi.mocked(api.createSession).mock.calls[1][4]).toBeUndefined();
});

test('chosen_files_and_folders_become_removable_chips_and_are_sent_with_the_new_session', async () => {
	vi.mocked(api.pickSessionFolder).mockResolvedValue('/home/me/notes');
	vi.mocked(api.pickSessionFiles).mockResolvedValue(['/home/me/lecture.pdf', '/home/me/a.md']);
	vi.mocked(api.createSession).mockResolvedValue({ id: 'session_2' } as never);
	const screen = await render(NewSession);
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-folder').click();
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-file').click();
	await expect.element(screen.getByText('lecture.pdf')).toBeVisible();
	await screen.getByRole('button', { name: 'Remove a.md' }).click();
	await screen.getByRole('textbox').fill('Teach me');
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await expect.poll(() => vi.mocked(api.createSession).mock.calls.length).toBe(1);
	expect(vi.mocked(api.createSession).mock.calls[0][6]).toEqual([
		'/home/me/notes',
		'/home/me/lecture.pdf'
	]);
});

test('attaching_files_and_folders_lives_in_the_composer_menu_not_in_separate_buttons', async () => {
	const screen = await render(NewSession);
	await expect
		.element(screen.getByRole('button', { name: 'Attach folder' }))
		.not.toBeInTheDocument();
	await expect.element(screen.getByRole('button', { name: 'Attach file' })).not.toBeInTheDocument();
	await screen.getByTestId('composer-attach').click();
	await expect.element(screen.getByTestId('composer-attach-image')).toBeVisible();
	await expect.element(screen.getByTestId('composer-attach-file')).toBeVisible();
	await expect.element(screen.getByTestId('composer-attach-folder')).toBeVisible();
});

test('an_image_only_message_starts_an_untitled_session_and_stashes_its_images', async () => {
	const image: api.UserImage = { sha256: 'b'.repeat(64), extension: 'png', width: 5, height: 5 };
	vi.mocked(api.uploadImage).mockResolvedValue(image);
	vi.mocked(api.createSession).mockResolvedValue({ id: 'session_img' } as never);
	const screen = await render(NewSession);
	const input = document.querySelector<HTMLInputElement>('[data-testid="composer-image-input"]')!;
	const transfer = new DataTransfer();
	transfer.items.add(new File([new Uint8Array(4)], 'a.png', { type: 'image/png' }));
	input.files = transfer.files;
	input.dispatchEvent(new Event('change', { bubbles: true }));
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await expect.poll(() => vi.mocked(api.createSession).mock.calls.length).toBe(1);
	expect(vi.mocked(api.createSession).mock.calls[0]![0]).toBe('');
	await expect
		.poll(() => readOpening('session_img'))
		.toEqual({
			text: '',
			attempted: false,
			images: [image]
		});
});

test('a_text_only_model_keeps_an_image_only_message_from_being_sent', async () => {
	const textOnly = structuredClone(testCatalog);
	for (const account of textOnly.accounts)
		for (const model of account.models) model.accepts_images = false;
	vi.mocked(api.getModels).mockResolvedValue(textOnly);
	const screen = await render(NewSession);
	await expect.poll(() => models.catalog).toBeDefined();
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-image').click();
	await expect
		.element(screen.getByTestId('composer-images-notice'))
		.toHaveTextContent('Current model does not accept images');
});

test('a_pending_start_freezes_its_attachments_and_stashes_the_ones_it_started_with', async () => {
	const image: api.UserImage = { sha256: 'c'.repeat(64), extension: 'png', width: 4, height: 4 };
	vi.mocked(api.uploadImage).mockResolvedValue(image);
	vi.mocked(api.pickSessionFiles).mockResolvedValue(['/home/me/lecture.pdf']);
	let finish: (created: { id: string }) => void = () => {};
	vi.mocked(api.createSession).mockReturnValue(
		new Promise((resolve) => {
			finish = resolve as typeof finish;
		})
	);
	const screen = await render(NewSession);
	await screen.getByTestId('composer-attach').click();
	await screen.getByTestId('composer-attach-file').click();
	await expect.element(screen.getByText('lecture.pdf')).toBeVisible();
	const input = document.querySelector<HTMLInputElement>('[data-testid="composer-image-input"]')!;
	const transfer = new DataTransfer();
	transfer.items.add(new File([new Uint8Array(4)], 'a.png', { type: 'image/png' }));
	input.files = transfer.files;
	input.dispatchEvent(new Event('change', { bubbles: true }));
	await expect.element(screen.getByRole('button', { name: 'Send', exact: true })).toBeEnabled();
	await screen.getByRole('button', { name: 'Send', exact: true }).click();
	await expect.poll(() => vi.mocked(api.createSession).mock.calls.length).toBe(1);

	const pasted = new ClipboardEvent('paste', {
		clipboardData: (() => {
			const more = new DataTransfer();
			more.items.add(new File([new Uint8Array(4)], 'b.png', { type: 'image/png' }));
			return more;
		})(),
		bubbles: true,
		cancelable: true
	});
	screen.getByRole('textbox').element().dispatchEvent(pasted);
	await expect.element(screen.getByRole('button', { name: 'Remove lecture.pdf' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Remove image a.png' })).toBeDisabled();
	expect(api.uploadImage).toHaveBeenCalledTimes(1);
	finish({ id: 'session_frozen' });

	await expect
		.poll(() => readOpening('session_frozen'))
		.toEqual({ text: '', attempted: false, images: [image] });
	expect(vi.mocked(api.createSession).mock.calls[0]![6]).toEqual(['/home/me/lecture.pdf']);
});
