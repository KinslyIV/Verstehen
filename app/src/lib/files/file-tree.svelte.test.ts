import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import FileTree from './file-tree.svelte';
import { SessionFilesController } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn(),
	listSessionFileTree: vi.fn()
}));

test('inherited_roots_show_under_a_from_folder_heading_without_a_detach_button', async () => {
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
	await expect.element(page.getByRole('button', { name: 'Detach own' })).toBeVisible();
	await expect.element(page.getByRole('button', { name: 'Detach shelf' })).not.toBeInTheDocument();
});

test('copy_path_copies_paths_for_own_inherited_and_nested_items', async () => {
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

	await page.getByRole('button', { name: 'Copy path of own' }).click({ force: true });
	expect(writeText).toHaveBeenLastCalledWith('/own');
	await expect.element(page.getByRole('button', { name: 'Copied path of own' })).toBeVisible();

	await page.getByRole('button', { name: 'Copy path of shelf' }).click({ force: true });
	expect(writeText).toHaveBeenLastCalledWith('/shelf');

	await page.getByRole('button', { name: 'own', exact: true }).click();
	await expect.element(page.getByRole('button', { name: 'sub', exact: true })).toBeVisible();
	await expect.element(page.getByRole('button', { name: 'readme.md', exact: true })).toBeVisible();

	await page.getByRole('button', { name: 'Copy path of sub' }).click({ force: true });
	expect(writeText).toHaveBeenLastCalledWith('/own/sub');

	await page.getByRole('button', { name: 'Copy path of readme.md' }).click({ force: true });
	expect(writeText).toHaveBeenLastCalledWith('/own/readme.md');
});
