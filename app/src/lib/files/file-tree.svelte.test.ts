import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import FileTree from './file-tree.svelte';
import { SessionFilesController } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn()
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
