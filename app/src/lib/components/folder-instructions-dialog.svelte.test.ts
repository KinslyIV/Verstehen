import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import FolderInstructionsDialog from './folder-instructions-dialog.svelte';

const text = () => page.getByRole('textbox', { name: 'Instructions' });
const save = () => page.getByRole('button', { name: 'Save' });

test('saving_sends_the_edited_text_and_closes', async () => {
	const onsave = vi.fn(async () => {});
	const onclose = vi.fn();
	render(FolderInstructionsDialog, {
		folder: { name: 'Physics', instructions: 'Use SI units.' },
		onsave,
		onclose
	});
	await expect.element(text()).toHaveValue('Use SI units.');
	await expect.element(save()).toBeDisabled();
	await text().fill('Use SI units.\n\nExamples from mechanics.');
	await save().click();
	await vi.waitFor(() => expect(onclose).toHaveBeenCalledOnce());
	expect(onsave).toHaveBeenCalledWith('Use SI units.\n\nExamples from mechanics.');
});

test('a_failed_save_keeps_the_dialog_open_with_the_error', async () => {
	const onclose = vi.fn();
	render(FolderInstructionsDialog, {
		folder: { name: 'Physics' },
		onsave: async () => {
			throw new Error('Folder no longer exists.');
		},
		onclose
	});
	await text().fill('Be brief.');
	await save().click();
	await expect.element(page.getByRole('alert')).toHaveTextContent('Folder no longer exists.');
	expect(onclose).not.toHaveBeenCalled();
	await expect.element(text()).toHaveValue('Be brief.');
});

test('clearing_the_text_saves_an_empty_string', async () => {
	const onsave = vi.fn(async () => {});
	render(FolderInstructionsDialog, {
		folder: { name: 'Physics', instructions: 'Old.' },
		onsave,
		onclose: () => {}
	});
	await text().fill('');
	await save().click();
	await vi.waitFor(() => expect(onsave).toHaveBeenCalledWith(''));
});
