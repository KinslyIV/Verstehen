import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import DeleteFolderDialog from './delete-folder-dialog.svelte';

const folder = {
	id: 'f1',
	name: 'Wissensbasierte Systeme',
	parent_id: null,
	created_at: '2026-12-15T00:00:00Z'
};

test('folder_with_sessions_and_notes_shows_summary_and_sends_selected_mode', async () => {
	const onconfirm = vi.fn().mockResolvedValue(undefined);
	const screen = await render(DeleteFolderDialog, {
		folder,
		scope: {
			parent_id: null,
			folder_ids: ['f1', 'f2'],
			chat_ids: ['s1', 's2'],
			note_ids: ['src_1']
		},
		parentName: null,
		hasSyllabus: true,
		hasInstructions: false,
		hasAttachedFiles: true,
		onconfirm,
		onclose: vi.fn()
	});

	await expect
		.element(screen.getByText(/permanently removes this folder, 1 subfolder, and 2 sessions/i))
		.toBeVisible();
	await expect
		.element(screen.getByText(/1 imported note inside will move to the top level/i))
		.toBeVisible();
	await expect
		.element(screen.getByText(/syllabus and attached file links will also be removed/i))
		.toBeVisible();
	await screen.getByTestId('delete-traces-checkbox').click();
	await screen.getByRole('button', { name: 'Delete', exact: true }).click();
	expect(onconfirm).toHaveBeenCalledWith('delete-nodes');
});

test('sessionless_folder_with_imported_notes_omits_traces_checkbox_and_uses_preserve_graph', async () => {
	const onconfirm = vi.fn().mockResolvedValue(undefined);
	const screen = await render(DeleteFolderDialog, {
		folder,
		scope: {
			parent_id: 'root',
			folder_ids: ['f1'],
			chat_ids: [],
			note_ids: ['src_1']
		},
		parentName: 'University',
		hasSyllabus: false,
		hasInstructions: false,
		hasAttachedFiles: false,
		onconfirm,
		onclose: vi.fn()
	});

	await expect.element(screen.getByTestId('delete-traces-checkbox')).not.toBeInTheDocument();
	await expect
		.element(screen.getByText(/1 imported note inside will move to “University”/i))
		.toBeVisible();
	await screen.getByRole('button', { name: 'Delete', exact: true }).click();
	expect(onconfirm).toHaveBeenCalledWith('preserve-graph');
});
