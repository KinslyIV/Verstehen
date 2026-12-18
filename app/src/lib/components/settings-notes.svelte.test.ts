import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import * as notes from '#lib/files/notes.svelte.js';
import SettingsNotes from './settings-notes.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getNotesCollection: vi.fn(async () => ({
		path: '/data/notes',
		is_default: true,
		warning: null
	})),
	pickSessionFolder: vi.fn(),
	moveNotesFolder: vi.fn(),
	useNotesFolder: vi.fn(),
	showNotesFolder: vi.fn()
}));

vi.mock('#lib/files/notes.svelte.js', async (original) => ({
	...(await original<typeof notes>()),
	settleOpenNotes: vi.fn(async () => true),
	reloadOpenNotes: vi.fn(),
	refreshNotesFolders: vi.fn()
}));

test('switching_folders_cancels_a_pending_move_and_preserves_open_drafts', async () => {
	vi.mocked(api.pickSessionFolder)
		.mockResolvedValueOnce('/home/me/Other')
		.mockResolvedValueOnce('/home/me/Notes');
	vi.mocked(api.useNotesFolder).mockResolvedValue({
		path: '/home/me/Notes',
		is_default: false,
		warning: null
	});
	render(SettingsNotes);
	await expect
		.element(page.getByTestId('notes-folder-path'))
		.toHaveTextContent('/data/notes (default)');
	await page.getByRole('button', { name: 'Move existing notes' }).click();
	const confirmation = page.getByTestId('notes-move-confirm');
	await expect.element(confirmation.getByText('/data/notes', { exact: true })).toBeVisible();
	await expect.element(confirmation.getByText('/home/me/Other', { exact: true })).toBeVisible();
	await page.getByRole('button', { name: 'Use existing folder' }).click();
	await expect.element(confirmation).not.toBeInTheDocument();
	await expect.element(page.getByTestId('notes-folder-path')).toHaveTextContent('/home/me/Notes');
	expect(api.moveNotesFolder).not.toHaveBeenCalled();
	expect(notes.settleOpenNotes).not.toHaveBeenCalled();
	expect(notes.refreshNotesFolders).toHaveBeenCalled();
	expect(notes.reloadOpenNotes).not.toHaveBeenCalled();
});

test('moving_asks_first_and_never_moves_while_a_note_is_unsaved', async () => {
	vi.mocked(api.pickSessionFolder).mockResolvedValue('/home/me/Moved');
	vi.mocked(notes.settleOpenNotes).mockResolvedValueOnce(false);
	render(SettingsNotes);
	await page.getByRole('button', { name: 'Move existing notes' }).click();
	await expect.element(page.getByText('/home/me/Moved', { exact: true })).toBeVisible();
	await page.getByRole('button', { name: 'Move notes' }).click();
	await expect
		.element(page.getByRole('alert'))
		.toHaveTextContent('Save or resolve your open notes before moving them.');
	expect(api.moveNotesFolder).not.toHaveBeenCalled();

	vi.mocked(api.moveNotesFolder).mockResolvedValue({
		path: '/home/me/Moved',
		is_default: false,
		warning: null
	});
	await page.getByRole('button', { name: 'Move notes' }).click();
	await expect
		.element(page.getByTestId('notes-folder-status'))
		.toHaveTextContent('Your notes were moved to /home/me/Moved.');
	expect(api.moveNotesFolder).toHaveBeenCalledWith('/home/me/Moved');
	expect(notes.reloadOpenNotes).toHaveBeenCalled();
});

test('cancelling_the_folder_dialog_or_the_confirmation_changes_nothing', async () => {
	vi.mocked(api.pickSessionFolder).mockResolvedValueOnce(null);
	render(SettingsNotes);
	await page.getByRole('button', { name: 'Move existing notes' }).click();
	await expect.element(page.getByTestId('notes-move-confirm')).not.toBeInTheDocument();
	vi.mocked(api.pickSessionFolder).mockResolvedValueOnce('/home/me/Other');
	await page.getByRole('button', { name: 'Move existing notes' }).click();
	await page.getByRole('button', { name: 'Cancel' }).click();
	await expect.element(page.getByTestId('notes-move-confirm')).not.toBeInTheDocument();
	expect(api.moveNotesFolder).not.toHaveBeenCalled();
});
