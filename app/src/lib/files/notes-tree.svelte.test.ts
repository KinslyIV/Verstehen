import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page, userEvent } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import FileTree from './file-tree.svelte';
import { SessionNotesController } from './notes.svelte.js';
import NotesTree from './notes-tree.svelte';
import { SessionFilesController } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn(),
	listSessionFileTree: vi.fn(),
	createNotesFolder: vi.fn(),
	createNoteInFolder: vi.fn(),
	getSessionNotes: vi.fn(async () => ({ notes: [], active_path: null })),
	saveSessionNotes: vi.fn(async (_id: string, state: { paths: string[]; active_path: string }) => ({
		notes: state.paths.map((path) => ({ path, name: path.split('/').at(-1)!, exists: true })),
		active_path: state.active_path
	})),
	readNote: vi.fn(async () => ({ text: '', version: 'v1' }))
}));

const listings: Record<string, api.TreeEntry[]> = {
	'': [
		{ name: 'algebra', path: '/notes/algebra', kind: 'folder' },
		{ name: 'inbox.md', path: '/notes/inbox.md', kind: 'file', preview: 'markdown' },
		{ name: 'scan.pdf', path: '/notes/scan.pdf', kind: 'file', preview: 'pdf' }
	],
	algebra: [
		{ name: 'groups.md', path: '/notes/algebra/groups.md', kind: 'file', preview: 'markdown' }
	]
};

async function controllers() {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [{ path: '/course', kind: 'folder', name: 'course', exists: true }],
		inherited: [],
		viewer_state: { tree_open: true },
		notes_collection: '/notes'
	});
	vi.mocked(api.listSessionFileTree).mockImplementation(async (_id, root, rel) =>
		root === '/notes' ? (listings[rel ?? ''] ?? []) : []
	);
	const files = new SessionFilesController('s1');
	await files.load();
	return { files, notes: new SessionNotesController('s1') };
}

test('notes_tree_lists_my_notes_with_folders_and_markdown_only_and_opens_notes', async () => {
	const { files, notes } = await controllers();
	render(NotesTree, { files, notes });

	await expect.element(page.getByRole('button', { name: 'My notes' })).toBeVisible();
	await expect.element(page.getByRole('button', { name: 'inbox.md' })).toBeVisible();
	await expect.element(page.getByRole('button', { name: 'scan.pdf' })).not.toBeInTheDocument();
	await expect.element(page.getByRole('button', { name: 'course', exact: true })).toBeVisible();

	await page.getByRole('button', { name: 'algebra', exact: true }).click();
	await page.getByRole('button', { name: 'groups.md' }).click();
	await expect.poll(() => notes.activePath).toBe('/notes/algebra/groups.md');
});

test('returning_to_notes_keeps_a_collapsed_collection_closed', async () => {
	const controllersForSession = await controllers();
	const screen = await render(NotesTree, controllersForSession);
	const root = page.getByRole('button', { name: 'My notes', exact: true });
	await expect.element(root).toHaveAttribute('aria-expanded', 'true');
	await root.click();
	await screen.unmount();
	await render(NotesTree, controllersForSession);
	await expect.element(root).toHaveAttribute('aria-expanded', 'false');
});

test('new_folder_and_new_note_are_created_inline_and_the_files_tree_shares_the_folder', async () => {
	const { files, notes } = await controllers();
	render(NotesTree, { files, notes });
	await expect.element(page.getByRole('button', { name: 'algebra', exact: true })).toBeVisible();

	vi.mocked(api.createNotesFolder).mockImplementation(async () => {
		listings.algebra = [
			...listings.algebra,
			{ name: 'rings', path: '/notes/algebra/rings', kind: 'folder' }
		];
		return '/notes/algebra/rings';
	});
	await page.getByRole('button', { name: 'More actions for algebra' }).click();
	const menu = page.getByTestId('file-context-menu');
	await expect.element(menu.getByRole('menuitem', { name: 'Detach' })).not.toBeInTheDocument();
	await menu.getByRole('menuitem', { name: 'New folder here' }).click();
	await expect.element(page.getByRole('textbox', { name: 'New folder name' })).toHaveFocus();
	await userEvent.keyboard('rings{Enter}');
	expect(api.createNotesFolder).toHaveBeenCalledWith('s1', '/notes/algebra', 'rings');
	await expect.element(page.getByRole('button', { name: 'rings', exact: true })).toBeVisible();

	vi.mocked(api.createNoteInFolder).mockRejectedValueOnce(new Error('Enter a valid name.'));
	await page.getByRole('button', { name: 'More actions for rings' }).click();
	await page.getByRole('menuitem', { name: 'New note here' }).click();
	await expect.element(page.getByRole('textbox', { name: 'New note name' })).toHaveFocus();
	await userEvent.keyboard('bad{Enter}');
	await expect.element(page.getByRole('alert')).toHaveTextContent('Enter a valid name.');
	await expect.element(page.getByRole('textbox', { name: 'New note name' })).toHaveFocus();

	vi.mocked(api.createNoteInFolder).mockResolvedValueOnce('/notes/algebra/rings/ideals.md');
	await userEvent.fill(page.getByRole('textbox', { name: 'New note name' }), 'ideals');
	await userEvent.keyboard('{Enter}');
	await expect.poll(() => notes.activePath).toBe('/notes/algebra/rings/ideals.md');
	expect(api.createNoteInFolder).toHaveBeenLastCalledWith('s1', '/notes/algebra/rings', 'ideals');

	render(FileTree, { files, oneditnote: vi.fn() });
	await expect
		.element(page.getByTestId('file-tree').getByRole('button', { name: 'course', exact: true }))
		.toBeVisible();
	await expect
		.element(page.getByTestId('file-tree').getByRole('button', { name: 'My notes' }))
		.not.toBeInTheDocument();
});
