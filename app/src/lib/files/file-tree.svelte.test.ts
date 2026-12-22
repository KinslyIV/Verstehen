import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import FileTree from './file-tree.svelte';
import { SessionFilesController } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn(),
	listSessionFileTree: vi.fn(),
	detachSessionFile: vi.fn()
}));

test('inherited_roots_show_under_a_from_folder_heading_without_detach_in_their_menu', async () => {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [{ path: '/own', kind: 'folder', name: 'own', exists: true }],
		inherited: [
			{
				path: '/shelf',
				kind: 'folder',
				name: 'shelf',
				exists: true,
				folder_id: 'f1',
				folder_name: 'Shelf'
			}
		],
		viewer_state: { tree_open: true }
	});
	const files = new SessionFilesController('s1');
	await files.load();
	render(FileTree, { files });
	await expect.element(page.getByText('From Shelf')).toBeVisible();
	await expect.element(page.getByText('shelf', { exact: true })).toBeVisible();

	await page.getByRole('button', { name: 'More actions for own' }).click();
	const ownMenu = page.getByTestId('file-context-menu');
	await expect.element(ownMenu.getByRole('menuitem', { name: 'Copy path' })).toBeVisible();
	const detachItem = ownMenu.getByRole('menuitem', { name: 'Detach' });
	await expect.element(detachItem).toBeVisible();
	await expect.element(detachItem).toHaveAttribute('data-variant', 'destructive');
	await userEvent.keyboard('{Escape}');
	await expect.element(ownMenu).not.toBeInTheDocument();

	await page.getByRole('button', { name: 'More actions for shelf' }).click();
	const shelfMenu = page.getByTestId('file-context-menu');
	await expect.element(shelfMenu.getByRole('menuitem', { name: 'Copy path' })).toBeVisible();
	await expect.element(shelfMenu.getByRole('menuitem', { name: 'Detach' })).not.toBeInTheDocument();
});

test('copy_path_copies_paths_and_shows_feedback_for_own_inherited_and_nested_items', async () => {
	const writeText = vi.fn(async () => {});
	Object.defineProperty(navigator, 'clipboard', {
		configurable: true,
		value: { writeText }
	});
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [{ path: '/own', kind: 'folder', name: 'own', exists: true }],
		inherited: [
			{
				path: '/shelf',
				kind: 'folder',
				name: 'shelf',
				exists: true,
				folder_id: 'f1',
				folder_name: 'Shelf'
			}
		],
		viewer_state: { tree_open: true }
	});
	vi.mocked(api.listSessionFileTree).mockResolvedValue([
		{ name: 'sub', path: '/own/sub', kind: 'folder' },
		{ name: 'readme.md', path: '/own/readme.md', kind: 'file', preview: 'markdown' }
	]);
	const files = new SessionFilesController('s1');
	await files.load();
	render(FileTree, { files });

	await page.getByRole('button', { name: 'More actions for own' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(writeText).toHaveBeenLastCalledWith('/own');
	await expect.element(page.getByTestId('copy-path-feedback').first()).toHaveTextContent('Copied');

	await page.getByRole('button', { name: 'More actions for shelf' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(writeText).toHaveBeenLastCalledWith('/shelf');

	await page.getByRole('button', { name: 'own', exact: true }).click();
	await expect.element(page.getByRole('button', { name: 'sub', exact: true })).toBeVisible();
	await expect.element(page.getByRole('button', { name: 'readme.md', exact: true })).toBeVisible();

	await page.getByRole('button', { name: 'More actions for sub' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(writeText).toHaveBeenLastCalledWith('/own/sub');

	await page.getByRole('button', { name: 'More actions for readme.md' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	expect(writeText).toHaveBeenLastCalledWith('/own/readme.md');
	writeText.mockRejectedValueOnce(new Error('Clipboard unavailable'));
	await page.getByRole('button', { name: 'More actions for readme.md' }).click();
	await page.getByRole('menuitem', { name: 'Copy path' }).click();
	await expect.element(page.getByText('Copy failed')).toBeVisible();
});

test('markdown_file_opens_edit_in_notes_from_both_ellipsis_and_right_click', async () => {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [
			{ path: '/notes.md', kind: 'file', name: 'notes.md', exists: true, preview: 'markdown' }
		],
		inherited: [],
		viewer_state: { tree_open: true }
	});
	const oneditnote = vi.fn();
	const files = new SessionFilesController('s1');
	await files.load();
	render(FileTree, { files, oneditnote });

	await page.getByRole('button', { name: 'More actions for notes.md' }).click();
	await page.getByRole('menuitem', { name: 'Edit in Notes' }).click();
	expect(oneditnote).toHaveBeenCalledWith('/notes.md');

	await page.getByRole('button', { name: 'notes.md', exact: true }).click({ button: 'right' });
	const menu = page.getByTestId('file-context-menu');
	await expect.element(menu.getByRole('menuitem', { name: 'Edit in Notes' })).toBeVisible();
	await expect.element(menu.getByRole('menuitem', { name: 'Copy path' })).toBeVisible();
	await expect.element(menu.getByRole('menuitem', { name: 'Detach' })).toBeVisible();
});

test('missing_roots_keep_copy_path_and_detach_reachable_without_create_or_edit_actions', async () => {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [
			{ path: '/lost-dir', kind: 'folder', name: 'lost-dir', exists: false },
			{ path: '/lost.md', kind: 'file', name: 'lost.md', exists: false, preview: 'markdown' }
		],
		inherited: [],
		viewer_state: { tree_open: true }
	});
	vi.mocked(api.detachSessionFile).mockResolvedValue({
		attachments: [{ path: '/lost-dir', kind: 'folder', name: 'lost-dir', exists: false }],
		inherited: [],
		viewer_state: { tree_open: true }
	});
	const files = new SessionFilesController('s1');
	await files.load();
	render(FileTree, { files, oneditnote: vi.fn() });

	await expect.element(page.getByRole('button', { name: 'lost-dir', exact: true })).toBeDisabled();
	await expect.element(page.getByRole('button', { name: 'lost.md', exact: true })).toBeDisabled();

	await page.getByRole('button', { name: 'More actions for lost-dir' }).click();
	const folderMenu = page.getByTestId('file-context-menu');
	await expect.element(folderMenu.getByRole('menuitem', { name: 'Copy path' })).toBeVisible();
	await expect.element(folderMenu.getByRole('menuitem', { name: 'Detach' })).toBeVisible();
	await expect
		.element(folderMenu.getByRole('menuitem', { name: 'New note here' }))
		.not.toBeInTheDocument();
	await userEvent.keyboard('{Escape}');

	await page.getByRole('button', { name: 'More actions for lost.md' }).click();
	const fileMenu = page.getByTestId('file-context-menu');
	await expect
		.element(fileMenu.getByRole('menuitem', { name: 'Edit in Notes' }))
		.not.toBeInTheDocument();
	await fileMenu.getByRole('menuitem', { name: 'Detach' }).click();
	expect(api.detachSessionFile).toHaveBeenCalledWith('s1', '/lost.md');
});
