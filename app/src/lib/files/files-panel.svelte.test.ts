import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import FilesPanel from './files-panel.svelte';
import { SessionFilesController } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn(),
	listSessionFileTree: vi.fn(),
	readSessionFileText: vi.fn(),
	saveSessionViewerState: vi.fn()
}));

const folder = { path: '/notes', kind: 'folder', name: 'notes', exists: true } as const;

beforeEach(() => {
	vi.clearAllMocks();
	vi.mocked(api.saveSessionViewerState).mockResolvedValue({
		attachments: [],
		viewer_state: { tree_open: true }
	});
	vi.mocked(api.listSessionFileTree).mockResolvedValue([
		{ name: 'sub', path: '/notes/sub', kind: 'folder' },
		{ name: 'a.md', path: '/notes/a.md', kind: 'file', preview: 'markdown' },
		{ name: 'main.py', path: '/notes/main.py', kind: 'file', preview: 'code' },
		{ name: 'data.bin', path: '/notes/data.bin', kind: 'file', preview: 'unsupported' }
	]);
});

function mount(attachments: api.AttachedItem[] = [folder]) {
	vi.mocked(api.getSessionFiles).mockResolvedValue({
		attachments,
		viewer_state: { tree_open: true }
	});
	return render(FilesPanel, { files: new SessionFilesController('s1') });
}

test('an_empty_session_offers_to_attach_a_folder_or_file', async () => {
	const screen = await mount([]);
	await expect.element(screen.getByTestId('files-empty')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Attach folder' })).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Attach file' })).toBeVisible();
});

test('expanding_an_attached_folder_lists_its_entries_and_opening_markdown_rewrites_relative_images', async () => {
	vi.mocked(api.readSessionFileText).mockResolvedValue(
		'# Title\n\n![fig](./figures/a.png)\n\n![web](https://evil.test/x.png)\n'
	);
	const screen = await mount();
	await screen.getByRole('button', { name: 'notes' }).click();
	await screen.getByRole('button', { name: 'a.md' }).click();
	await expect.element(screen.getByRole('heading', { name: 'Title' })).toBeVisible();
	const images = screen.container.querySelectorAll('[data-testid="markdown-viewer"] img');
	expect(images).toHaveLength(1);
	expect(images[0].getAttribute('src')).toBe(
		'/api/files/sessions/s1/content?path=%2Fnotes%2Ffigures%2Fa.png'
	);
	await expect.element(screen.getByRole('tab', { name: 'a.md' })).toBeVisible();
});

test('code_files_render_highlighted_with_line_numbers', async () => {
	vi.mocked(api.readSessionFileText).mockResolvedValue('def f():\n    return 1\n');
	const screen = await mount();
	await screen.getByRole('button', { name: 'notes' }).click();
	await screen.getByRole('button', { name: 'main.py' }).click();
	await expect.element(screen.getByTestId('code-viewer')).toBeVisible();
	await expect.poll(() => screen.container.querySelectorAll('.code-line').length).toBe(2);
});

test('unsupported_files_show_a_clean_notice_and_missing_files_offer_close', async () => {
	const screen = await mount();
	await screen.getByRole('button', { name: 'notes' }).click();
	await screen.getByRole('button', { name: 'data.bin' }).click();
	await expect.element(screen.getByTestId('file-unsupported')).toBeVisible();
	vi.mocked(api.readSessionFileText).mockRejectedValue(
		new api.ApiError(404, undefined, 'That file no longer exists.')
	);
	await screen.getByRole('button', { name: 'main.py' }).click();
	await expect
		.element(screen.getByTestId('file-error'))
		.toMatchTextContent(/That file no longer exists\./);
	await screen.getByRole('button', { name: 'Close tab' }).click();
	await expect.element(screen.getByTestId('file-error')).not.toBeInTheDocument();
});

test('the_file_tree_folds_away_with_one_click', async () => {
	const screen = await mount();
	await expect.element(screen.getByTestId('file-tree')).toBeVisible();
	await screen.getByRole('button', { name: 'Toggle file tree' }).click();
	await expect.element(screen.getByTestId('file-tree')).not.toBeInTheDocument();
});
