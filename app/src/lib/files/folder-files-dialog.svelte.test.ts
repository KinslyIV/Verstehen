import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import FolderFilesDialog from './folder-files-dialog.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getFolderFiles: vi.fn(),
	attachFolderFiles: vi.fn(),
	detachFolderFile: vi.fn(),
	pickSessionFolder: vi.fn(),
	pickSessionFiles: vi.fn()
}));

const notes: api.AttachedItem = { path: '/notes', kind: 'folder', name: 'notes', exists: true };
const lost: api.AttachedItem = { path: '/lost.pdf', kind: 'file', name: 'lost.pdf', exists: false };
const folder = { id: 'f1', name: 'Shelf' };

beforeEach(() => {
	vi.clearAllMocks();
	vi.mocked(api.getFolderFiles).mockResolvedValue({ attachments: [notes, lost] });
});

test('the_dialog_lists_the_folders_attachments_with_a_missing_mark', async () => {
	render(FolderFilesDialog, { folder, onclose: () => {} });
	await expect.element(page.getByText('Shelf')).toBeVisible();
	await expect.element(page.getByText('notes', { exact: true })).toBeVisible();
	await expect.element(page.getByText('Missing')).toBeVisible();
	await expect
		.element(page.getByText('Sessions in this folder and its subfolders can read these.'))
		.toBeVisible();
});

test('attaching_a_picked_folder_updates_the_list_and_announces_the_change', async () => {
	const changed = vi.fn();
	window.addEventListener('verstehen:folder-files-changed', changed);
	vi.mocked(api.pickSessionFolder).mockResolvedValue('/lib');
	vi.mocked(api.attachFolderFiles).mockResolvedValue({
		attachments: [notes, lost, { path: '/lib', kind: 'folder', name: 'lib', exists: true }]
	});
	render(FolderFilesDialog, { folder, onclose: () => {} });
	await page.getByRole('button', { name: '+ Folder' }).click();
	await expect.element(page.getByText('lib', { exact: true })).toBeVisible();
	expect(api.attachFolderFiles).toHaveBeenCalledWith('f1', ['/lib']);
	expect(changed).toHaveBeenCalledOnce();
	window.removeEventListener('verstehen:folder-files-changed', changed);
});

test('detaching_an_item_removes_it_and_announces_the_change', async () => {
	const changed = vi.fn();
	window.addEventListener('verstehen:folder-files-changed', changed);
	vi.mocked(api.detachFolderFile).mockResolvedValue({ attachments: [lost] });
	render(FolderFilesDialog, { folder, onclose: () => {} });
	await page.getByRole('button', { name: 'Detach notes' }).click();
	expect(api.detachFolderFile).toHaveBeenCalledWith('f1', '/notes');
	await expect.element(page.getByRole('button', { name: 'Detach notes' })).not.toBeInTheDocument();
	expect(changed).toHaveBeenCalledOnce();
	window.removeEventListener('verstehen:folder-files-changed', changed);
});

test('attach_buttons_stay_disabled_until_the_first_read_settles', async () => {
	let finish!: (state: { attachments: api.AttachedItem[] }) => void;
	vi.mocked(api.getFolderFiles).mockReturnValue(new Promise((resolve) => (finish = resolve)));
	render(FolderFilesDialog, { folder, onclose: () => {} });
	await expect.element(page.getByRole('button', { name: '+ Folder' })).toBeDisabled();
	await expect.element(page.getByRole('button', { name: '+ File' })).toBeDisabled();
	finish({ attachments: [notes] });
	await expect.element(page.getByRole('button', { name: '+ Folder' })).toBeEnabled();
});

test('a_failed_first_read_stops_loading_and_retry_reads_again', async () => {
	vi.mocked(api.getFolderFiles).mockRejectedValueOnce(new Error('Server unavailable'));
	render(FolderFilesDialog, { folder, onclose: () => {} });
	await expect.element(page.getByRole('alert')).toHaveTextContent('Server unavailable');
	await expect.element(page.getByText('Loading…')).not.toBeInTheDocument();
	await page.getByRole('button', { name: 'Retry' }).click();
	await expect.element(page.getByText('notes', { exact: true })).toBeVisible();
	await expect.element(page.getByRole('alert')).not.toBeInTheDocument();
	await expect.element(page.getByRole('button', { name: '+ Folder' })).toBeEnabled();
});

test('copy_path_copies_the_attached_items_full_path', async () => {
	const writeText = vi.fn(async () => {});
	Object.defineProperty(navigator, 'clipboard', {
		configurable: true,
		value: { writeText }
	});
	render(FolderFilesDialog, { folder, onclose: () => {} });
	await expect.element(page.getByText('notes', { exact: true })).toBeVisible();

	await page.getByRole('button', { name: 'Copy path of notes' }).click();
	expect(writeText).toHaveBeenLastCalledWith('/notes');
	await expect.element(page.getByRole('button', { name: 'Copied path of notes' })).toBeVisible();

	await page.getByRole('button', { name: 'Copy path of lost.pdf' }).click();
	expect(writeText).toHaveBeenLastCalledWith('/lost.pdf');
});
