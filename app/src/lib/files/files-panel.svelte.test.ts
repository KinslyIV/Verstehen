import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import FilesPanel from './files-panel.svelte';
import { SessionFilesController } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn(),
	readSessionFileText: vi.fn(),
	listSessionFileTree: vi.fn(),
	saveSessionViewerState: vi.fn(async (_id, state) => ({
		attachments: [],
		inherited: [],
		viewer_state: state
	}))
}));

beforeEach(() => {
	vi.clearAllMocks();
});

test('custom_empty_message_shows_when_no_files_are_attached', async () => {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [],
		inherited: [],
		viewer_state: { tree_open: true }
	});
	const files = new SessionFilesController('c1');
	await files.load();
	render(FilesPanel, {
		files,
		emptyMessage: 'Attach a folder or file to read it here beside your terminals.'
	});
	await expect
		.element(page.getByText('Attach a folder or file to read it here beside your terminals.'))
		.toBeVisible();
});

test('viewer_only_mode_hides_selection_toolbar_even_when_text_is_selected', async () => {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [
			{ path: '/notes.md', kind: 'file', name: 'notes.md', exists: true, preview: 'markdown' }
		],
		inherited: [],
		viewer_state: {
			tabs: [{ path: '/notes.md' }],
			active_path: '/notes.md',
			tree_open: true
		}
	});
	vi.mocked(api.readSessionFileText).mockResolvedValue('# Notes\n\nSelectable explanation here.');
	const files = new SessionFilesController('c1');
	await files.load();
	render(FilesPanel, { files });

	const paragraph = page.getByTestId('markdown-viewer').getByText('Selectable explanation here.');
	await expect.element(paragraph).toBeVisible();
	const node = paragraph.element().firstChild!;
	const range = document.createRange();
	range.selectNodeContents(node);
	const selection = window.getSelection()!;
	selection.removeAllRanges();
	selection.addRange(range);
	document.dispatchEvent(new Event('selectionchange'));

	await expect.element(page.getByTestId('file-selection-toolbar')).not.toBeInTheDocument();
	selection.removeAllRanges();
});

test('refresh_button_reloads_the_active_document_and_expanded_tree', async () => {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments: [{ path: '/notes', kind: 'folder', name: 'notes', exists: true }],
		inherited: [],
		viewer_state: {
			tabs: [{ path: '/notes/a.md', scroll_top: 0 }],
			active_path: '/notes/a.md',
			tree_open: true
		}
	});
	vi.mocked(api.readSessionFileText).mockResolvedValue('Original document');
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	const files = new SessionFilesController('s1');
	await files.load();
	await files.toggleDir('/notes', '/notes');
	render(FilesPanel, { files });
	await expect.element(page.getByTestId('markdown-viewer')).toHaveTextContent('Original document');
	vi.mocked(api.readSessionFileText).mockResolvedValue('Updated document');
	vi.mocked(api.listSessionFileTree).mockResolvedValue([
		{ name: 'new.txt', path: '/notes/new.txt', kind: 'file' }
	]);
	await page.getByRole('button', { name: 'Refresh files' }).click();
	await expect.element(page.getByTestId('markdown-viewer')).toHaveTextContent('Updated document');
	await expect.element(page.getByRole('button', { name: 'new.txt', exact: true })).toBeVisible();
	expect(files.tabs[0].scroll_top).toBe(0);
	await expect.element(page.getByRole('button', { name: 'Refresh files' })).toBeEnabled();
});
