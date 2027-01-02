import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { cdp } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import { SessionFilesController, directoryKey } from './store.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionFiles: vi.fn(),
	attachSessionFiles: vi.fn(),
	detachSessionFile: vi.fn(),
	listSessionFileTree: vi.fn(),
	saveSessionViewerState: vi.fn(),
	getFolderFiles: vi.fn(),
	attachFolderFiles: vi.fn(),
	detachFolderFile: vi.fn(),
	listFolderTree: vi.fn(),
	pickSessionFolder: vi.fn(),
	pickSessionFiles: vi.fn()
}));

const folder = { path: '/notes', kind: 'folder', name: 'notes', exists: true } as const;
const file = {
	path: '/books/a.pdf',
	kind: 'file',
	name: 'a.pdf',
	exists: true,
	preview: 'pdf'
} as const;
const other = { path: '/lib', kind: 'folder', name: 'lib', exists: true } as const;
const state = (
	attachments: api.AttachedItem[] = [folder],
	viewer_state: api.SessionViewerState = { tree_open: true },
	inherited: api.InheritedItem[] = []
): api.SessionFilesState => ({ attachments, inherited, viewer_state });
const shelfRoot: api.InheritedItem = {
	path: '/shelf',
	kind: 'folder',
	name: 'shelf',
	exists: true,
	folder_id: 'f1',
	folder_name: 'Shelf'
};

async function loaded(initial = state()) {
	vi.mocked(api.getSessionFiles).mockResolvedValue(initial);
	const files = new SessionFilesController('s1');
	await files.load();
	return files;
}

beforeEach(() => {
	vi.clearAllMocks();
	vi.useFakeTimers();
	vi.mocked(api.saveSessionViewerState).mockResolvedValue(state());
});
afterEach(() => vi.useRealTimers());

test('saved_attachments_tabs_and_tree_state_are_restored_on_load', async () => {
	const files = await loaded(
		state([folder], {
			tabs: [{ path: '/notes/a.md', scroll_top: 40 }],
			active_path: '/notes/a.md',
			tree_open: false
		})
	);
	expect(files.attachments).toEqual([folder]);
	expect(files.tabs).toEqual([{ path: '/notes/a.md', scroll_top: 40 }]);
	expect(files.activePath).toBe('/notes/a.md');
	expect(files.treeOpen).toBe(false);
});

test('attaching_a_folder_lists_its_first_level_and_attaching_files_adds_them', async () => {
	const files = await loaded(state([]));
	vi.mocked(api.pickSessionFolder).mockResolvedValue('/notes');
	vi.mocked(api.attachSessionFiles).mockResolvedValue(state([folder]));
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([folder]));
	vi.mocked(api.listSessionFileTree).mockResolvedValue([
		{ name: 'a.md', path: '/notes/a.md', kind: 'file', preview: 'markdown' }
	]);
	await files.attachFolder();
	expect(api.attachSessionFiles).toHaveBeenCalledWith('s1', ['/notes']);
	expect(files.directories.get(directoryKey('/notes', '/notes'))).toMatchObject({
		status: 'ready'
	});
	vi.mocked(api.pickSessionFiles).mockResolvedValue(['/books/a.pdf']);
	vi.mocked(api.attachSessionFiles).mockResolvedValue(state([folder, file]));
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([folder, file]));
	await files.attachFiles();
	expect(files.attachments.map((item) => item.path)).toEqual(['/notes', '/books/a.pdf']);
});

test('a_refused_attach_shows_the_error_and_keeps_the_attachments', async () => {
	const files = await loaded();
	vi.mocked(api.pickSessionFiles).mockResolvedValue(['/home/me/.ssh/id']);
	vi.mocked(api.attachSessionFiles).mockRejectedValue(
		new api.ApiError(400, undefined, 'That path is protected.')
	);
	await files.attachFiles();
	expect(files.error).toBe('That path is protected.');
	expect(files.attachments).toEqual([folder]);
});

test('creating_a_note_updates_its_parent_without_reopening_a_collapsed_folder', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/notes', '/notes/sub');
	await files.toggleDir('/notes', '/notes/sub');
	const entry = { name: 'a.md', path: '/notes/a.md', kind: 'file', preview: 'markdown' } as const;
	vi.mocked(api.listSessionFileTree).mockResolvedValue([entry]);
	files.refreshParent(entry.path);
	files.refreshParent('/notes/sub/b.md');
	await vi.waitFor(() =>
		expect(files.directories.get(directoryKey('/notes', '/notes'))).toMatchObject({
			entries: [entry]
		})
	);
	expect(files.directories.has(directoryKey('/notes', '/notes/sub'))).toBe(false);
	expect(files.expanded.has(directoryKey('/notes', '/notes/sub'))).toBe(false);
	expect(api.listSessionFileTree).toHaveBeenCalledTimes(3);
});

test('directories_are_listed_once_and_cached_until_the_root_is_detached', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/notes', '/notes');
	expect(api.listSessionFileTree).toHaveBeenCalledTimes(1);
	expect(api.listSessionFileTree).toHaveBeenCalledWith('s1', '/notes', '', expect.anything());
	await files.toggleDir('/notes', '/notes/sub');
	expect(vi.mocked(api.listSessionFileTree).mock.calls[1].slice(0, 3)).toEqual([
		's1',
		'/notes',
		'sub'
	]);
	vi.mocked(api.detachSessionFile).mockResolvedValue(state([], { tabs: [], tree_open: true }));
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([], { tabs: [], tree_open: true }));
	await files.detach('/notes');
	expect(files.directories.size).toBe(0);
	expect(files.attachments).toEqual([]);
});

test('tab_edits_made_while_detaching_are_kept_and_saved', async () => {
	const files = await loaded(
		state([folder, file, other], {
			tabs: [{ path: '/notes/a.md' }, { path: '/books/a.pdf' }],
			active_path: '/books/a.pdf',
			tree_open: true
		})
	);
	let finish!: (value: api.SessionFilesState) => void;
	vi.mocked(api.detachSessionFile).mockReturnValue(new Promise((resolve) => (finish = resolve)));
	const detaching = files.detach('/notes');
	await vi.advanceTimersByTimeAsync(0);
	files.openTab('/lib/x.md');
	vi.mocked(api.saveSessionViewerState).mockClear();
	finish(
		state([file, other], {
			tabs: [{ path: '/books/a.pdf' }],
			active_path: '/books/a.pdf',
			tree_open: true
		})
	);
	await detaching;
	await vi.advanceTimersByTimeAsync(0);
	expect(files.tabs.map((tab) => tab.path)).toEqual(['/books/a.pdf', '/lib/x.md']);
	expect(files.activePath).toBe('/lib/x.md');
	expect(api.saveSessionViewerState).toHaveBeenCalledWith(
		's1',
		expect.objectContaining({
			active_path: '/lib/x.md'
		})
	);
});

test('overlapping_actions_keep_busy_until_the_last_one_finishes', async () => {
	const files = await loaded(state([folder, file]));
	const finish: Array<(value: api.SessionFilesState) => void> = [];
	vi.mocked(api.detachSessionFile).mockImplementation(
		() => new Promise((resolve) => finish.push(resolve))
	);
	const first = files.detach('/notes');
	const second = files.detach('/books/a.pdf');
	await vi.advanceTimersByTimeAsync(0);
	finish[0](state([file]));
	await first;
	expect(files.busy).toBe(true);
	finish[1](state([]));
	await second;
	expect(files.busy).toBe(false);
});

test('detaching_adopts_the_tabs_the_backend_kept', async () => {
	const files = await loaded(
		state([folder, file], {
			tabs: [{ path: '/notes/a.md' }, { path: '/books/a.pdf' }],
			active_path: '/notes/a.md',
			tree_open: true
		})
	);
	vi.mocked(api.detachSessionFile).mockResolvedValue(
		state([file], {
			tabs: [{ path: '/books/a.pdf' }],
			active_path: '/books/a.pdf',
			tree_open: true
		})
	);
	await files.detach('/notes');
	expect(files.tabs.map((tab) => tab.path)).toEqual(['/books/a.pdf']);
	expect(files.activePath).toBe('/books/a.pdf');
});

test('opening_and_closing_tabs_activates_neighbours_and_saves_immediately', async () => {
	const files = await loaded();
	files.openTab('/notes/a.md');
	files.openTab('/notes/b.md');
	files.openTab('/notes/a.md');
	expect(files.tabs.map((tab) => tab.path)).toEqual(['/notes/a.md', '/notes/b.md']);
	expect(files.activePath).toBe('/notes/a.md');
	files.closeTab('/notes/a.md');
	expect(files.activePath).toBe('/notes/b.md');
	await vi.advanceTimersByTimeAsync(0);
	expect(api.saveSessionViewerState).toHaveBeenLastCalledWith('s1', {
		tabs: [{ path: '/notes/b.md' }],
		active_path: '/notes/b.md',
		tree_open: true
	});
});

test('opening_a_thirteenth_file_closes_the_oldest_inactive_tab', async () => {
	const files = await loaded();
	for (let i = 1; i <= 12; i++) files.openTab(`/notes/${i}.md`);
	files.setActiveTab('/notes/1.md');
	files.openTab('/notes/13.md');
	expect(files.tabs).toHaveLength(12);
	expect(files.tabs.map((tab) => tab.path)).not.toContain('/notes/2.md');
	expect(files.tabs.map((tab) => tab.path)).toContain('/notes/1.md');
	expect(files.activePath).toBe('/notes/13.md');
});

test('the_place_within_a_pdf_page_is_dropped_by_a_page_request_and_by_closing_the_tab', async () => {
	const files = await loaded();
	const place = { page: 3, into: 0.5, shown: 3 };
	files.openTab('/notes/a.pdf');
	files.keepPlace('/notes/a.pdf', place);
	files.openTab('/notes/a.pdf');
	expect(files.placeOf('/notes/a.pdf')).toEqual(place);
	files.openTab('/notes/a.pdf', { page: 3 });
	expect(files.placeOf('/notes/a.pdf')).toBeNull();
	files.keepPlace('/notes/a.pdf', place);
	files.closeTab('/notes/a.pdf');
	expect(files.placeOf('/notes/a.pdf')).toBeNull();
});

test('reading_positions_save_once_after_a_pause_and_never_overlap', async () => {
	const files = await loaded();
	files.openTab('/notes/a.md');
	await vi.advanceTimersByTimeAsync(0);
	vi.mocked(api.saveSessionViewerState).mockClear();
	files.updateTabPosition('/notes/a.md', { scroll_top: 10 });
	files.updateTabPosition('/notes/a.md', { scroll_top: 90 });
	await vi.advanceTimersByTimeAsync(299);
	expect(api.saveSessionViewerState).not.toHaveBeenCalled();
	await vi.advanceTimersByTimeAsync(1);
	expect(api.saveSessionViewerState).toHaveBeenCalledTimes(1);
	expect(vi.mocked(api.saveSessionViewerState).mock.calls[0][1].tabs).toEqual([
		{ path: '/notes/a.md', scroll_top: 90 }
	]);
});

test('citations_open_attached_files_at_a_page_and_unattached_ones_show_a_notice', async () => {
	const files = await loaded(state([folder, file]));
	files.openTab('/notes/a.md');
	await files.openCitation('/books/a.pdf', 12);
	expect(files.activePath).toBe('/books/a.pdf');
	expect(files.tabs.find((tab) => tab.path === '/books/a.pdf')?.page).toBe(12);
	expect(files.jump).toMatchObject({ path: '/books/a.pdf', page: 12 });
	await files.openCitation('/elsewhere/b.pdf', 3);
	expect(files.notice).toBe('b.pdf is not attached to this session any more.');
	expect(files.activePath).toBe('/books/a.pdf');
	expect(files.tabs).toHaveLength(2);
	files.dismissNotice();
	expect(files.notice).toBeNull();
});

test('a_citation_into_a_missing_root_explains_it_is_gone_from_disk', async () => {
	const files = await loaded(state([{ ...folder, exists: false }]));
	await files.openCitation('/notes/a.md');
	expect(files.notice).toBe('notes is no longer on disk.');
	expect(files.tabs).toEqual([]);
});

test('detach_saves_the_reading_position_when_the_save_before_it_failed', async () => {
	const files = await loaded(
		state([folder, file], {
			tabs: [{ path: '/books/a.pdf' }],
			active_path: '/books/a.pdf',
			tree_open: true
		})
	);
	files.updateTabPosition('/books/a.pdf', { page: 4 });
	vi.mocked(api.saveSessionViewerState).mockClear();
	vi.mocked(api.saveSessionViewerState).mockRejectedValueOnce(new Error('offline'));
	vi.mocked(api.detachSessionFile).mockResolvedValue(
		state([file], {
			tabs: [{ path: '/books/a.pdf' }],
			active_path: '/books/a.pdf',
			tree_open: true
		})
	);
	await files.detach('/notes');
	await vi.advanceTimersByTimeAsync(0);
	expect(files.error).toBeNull();
	expect(api.saveSessionViewerState).toHaveBeenLastCalledWith(
		's1',
		expect.objectContaining({ tabs: [{ path: '/books/a.pdf', page: 4 }] })
	);
	expect(vi.mocked(api.saveSessionViewerState).mock.calls.length).toBeGreaterThanOrEqual(2);
});

test('refreshing_adopts_inherited_roots_and_closes_tabs_that_lost_their_root', async () => {
	const files = await loaded(
		state([], { tabs: [{ path: '/shelf/a.md' }], active_path: '/shelf/a.md', tree_open: true }, [
			shelfRoot
		])
	);
	expect(files.inherited).toEqual([shelfRoot]);
	vi.mocked(api.getSessionFiles).mockResolvedValue(
		state([], { tabs: [{ path: '/shelf/a.md' }], active_path: '/shelf/a.md', tree_open: true })
	);
	await files.refresh();
	expect(files.inherited).toEqual([]);
	expect(files.tabs).toEqual([]);
	expect(files.activePath).toBeNull();
});

test('citations_open_files_inside_inherited_roots', async () => {
	const files = await loaded(state([], { tree_open: true }, [shelfRoot]));
	await files.openCitation('/shelf/a.md');
	expect(files.notice).toBeNull();
	expect(files.activePath).toBe('/shelf/a.md');
});

test('opening_a_citation_re_reads_the_roots_so_a_new_folder_root_is_found', async () => {
	const files = await loaded(state([], { tree_open: true }));
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([], { tree_open: true }, [shelfRoot]));
	await files.openCitation('/shelf/a.md');
	expect(files.notice).toBeNull();
	expect(files.activePath).toBe('/shelf/a.md');
});

test('a_slower_older_refresh_never_overwrites_a_newer_one', async () => {
	const files = await loaded(state([], { tree_open: true }));
	const answers: ((value: api.SessionFilesState) => void)[] = [];
	vi.mocked(api.getSessionFiles).mockImplementation(
		() => new Promise((resolve) => answers.push(resolve))
	);
	const older = files.refresh();
	const newer = files.refresh();
	answers[1](state([], { tree_open: true }, [shelfRoot]));
	await newer;
	answers[0](state([], { tree_open: true }));
	await older;
	expect(files.inherited).toEqual([shelfRoot]);
});

test('a_successful_refresh_clears_an_earlier_refresh_error_and_a_stale_failure_never_sets_one', async () => {
	const files = await loaded(state([], { tree_open: true }));
	vi.mocked(api.getSessionFiles).mockRejectedValueOnce(new Error('Offline'));
	await files.refresh();
	expect(files.error).toBe('Offline');
	vi.mocked(api.getSessionFiles).mockResolvedValueOnce(state([], { tree_open: true }));
	await files.refresh();
	expect(files.error).toBeNull();
	const answers: [(value: api.SessionFilesState) => void, (cause: Error) => void][] = [];
	vi.mocked(api.getSessionFiles).mockImplementation(
		() => new Promise((resolve, reject) => answers.push([resolve, reject]))
	);
	const older = files.refresh();
	const newer = files.refresh();
	answers[1][0](state([], { tree_open: true }));
	await newer;
	answers[0][1](new Error('Offline'));
	await older;
	expect(files.error).toBeNull();
});

test('a_vanished_inherited_root_forgets_its_cached_listings_and_expansion', async () => {
	const files = await loaded(state([], { tree_open: true }, [shelfRoot]));
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/shelf', '/shelf');
	expect(files.directories.has(directoryKey('/shelf', '/shelf'))).toBe(true);
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([], { tree_open: true }));
	await files.refresh();
	expect(files.directories.has(directoryKey('/shelf', '/shelf'))).toBe(false);
	expect(files.expanded.has(directoryKey('/shelf', '/shelf'))).toBe(false);
});

test('an_attach_response_never_overwrites_a_newer_refresh_of_the_inherited_roots', async () => {
	const files = await loaded(state([], { tree_open: true }));
	vi.mocked(api.pickSessionFolder).mockResolvedValue('/notes');
	vi.mocked(api.attachSessionFiles).mockResolvedValue(state([folder], { tree_open: true }, []));
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	const answers: ((value: api.SessionFilesState) => void)[] = [];
	vi.mocked(api.getSessionFiles).mockImplementation(
		() => new Promise((resolve) => answers.push(resolve))
	);
	const older = files.refresh();
	const attaching = files.attachFolder();
	await vi.advanceTimersByTimeAsync(0);
	answers[1](state([folder], { tree_open: true }, [shelfRoot]));
	await attaching;
	answers[0](state([folder], { tree_open: true }));
	await older;
	expect(files.inherited).toEqual([shelfRoot]);
	expect(files.attachments).toEqual([folder]);
});

test('a_listing_through_a_vanished_root_is_not_reused_by_another_root_over_the_same_path', async () => {
	const nested = { ...other, path: '/shelf/sub', name: 'sub' };
	const files = await loaded(state([nested], { tree_open: true }, [shelfRoot]));
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/shelf', '/shelf/sub');
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([nested], { tree_open: true }));
	await files.refresh();
	vi.mocked(api.listSessionFileTree).mockClear();
	await files.toggleDir('/shelf/sub', '/shelf/sub');
	expect(api.listSessionFileTree).toHaveBeenCalledWith('s1', '/shelf/sub', '', expect.anything());
});

test('a_listing_that_finishes_after_its_root_vanished_is_dropped', async () => {
	const files = await loaded(state([], { tree_open: true }, [shelfRoot]));
	let finish!: (entries: api.TreeEntry[]) => void;
	vi.mocked(api.listSessionFileTree).mockReturnValue(new Promise((resolve) => (finish = resolve)));
	const listing = files.toggleDir('/shelf', '/shelf');
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([], { tree_open: true }));
	await files.refresh();
	finish([]);
	await listing;
	expect(files.directories.size).toBe(0);
});

test('manual_refresh_relists_expanded_directories_in_place_and_forgets_collapsed_caches', async () => {
	const files = await loaded();
	const sub: api.TreeEntry = { name: 'sub', path: '/notes/sub', kind: 'folder' };
	vi.mocked(api.listSessionFileTree).mockResolvedValueOnce([sub]).mockResolvedValueOnce([]);
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/notes', '/notes/sub');
	await files.toggleDir('/notes', '/notes/sub');
	const original = files.directories.get(directoryKey('/notes', '/notes'));
	let finish!: (entries: api.TreeEntry[]) => void;
	vi.mocked(api.listSessionFileTree).mockReturnValueOnce(
		new Promise((resolve) => (finish = resolve))
	);
	const refreshing = files.refreshAll();
	await vi.advanceTimersByTimeAsync(0);
	expect(files.refreshing).toBe(true);
	expect(files.directories.get(directoryKey('/notes', '/notes'))).toBe(original);
	expect(files.directories.has(directoryKey('/notes', '/notes/sub'))).toBe(false);
	await files.refreshAll();
	finish([sub]);
	await refreshing;
	expect(files.refreshing).toBe(false);
	expect(files.reloadToken).toBe(1);
	vi.mocked(api.listSessionFileTree).mockResolvedValueOnce([
		{ name: 'new.txt', path: '/notes/sub/new.txt', kind: 'file' }
	]);
	await files.toggleDir('/notes', '/notes/sub');
	expect(files.directories.get(directoryKey('/notes', '/notes/sub'))).toMatchObject({
		entries: [{ name: 'new.txt' }]
	});
});

test('manual_refresh_prunes_deleted_expanded_subtrees_before_listing_children', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	for (const path of ['/notes/sub/deep', '/notes/sub', '/notes'])
		await files.toggleDir('/notes', path);
	vi.mocked(api.listSessionFileTree).mockClear();
	await files.refreshAll();
	expect(api.listSessionFileTree).toHaveBeenCalledTimes(1);
	expect([...files.expanded]).toEqual([directoryKey('/notes', '/notes')]);
	expect([...files.directories.keys()]).toEqual([directoryKey('/notes', '/notes')]);
});

test('a_failed_parent_listing_does_not_prune_an_expanded_child', async () => {
	const files = await loaded();
	const list = vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/notes', '/notes/sub');
	list.mockClear().mockRejectedValueOnce(new Error('Cannot list notes'));
	await files.refreshAll();
	expect(list.mock.calls.map((call) => call[2])).toEqual(['', 'sub']);
	expect(files.directories.get(directoryKey('/notes', '/notes'))?.status).toBe('error');
	expect(files.expanded.has(directoryKey('/notes', '/notes/sub'))).toBe(true);
});

test('manual_refresh_reads_roots_and_relists_expanded_children_shallowest_first', async () => {
	const files = await loaded();
	const sub: api.TreeEntry = { name: 'sub', path: '/notes/sub', kind: 'folder' };
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes/sub');
	await files.toggleDir('/notes', '/notes');
	vi.mocked(api.listSessionFileTree)
		.mockClear()
		.mockResolvedValueOnce([sub])
		.mockResolvedValueOnce([]);
	vi.mocked(api.getSessionFiles).mockResolvedValue(
		state([folder], { tree_open: true }, [shelfRoot])
	);
	await files.refreshAll();
	expect(files.inherited).toEqual([shelfRoot]);
	expect(vi.mocked(api.listSessionFileTree).mock.calls.map((call) => call[2])).toEqual(['', 'sub']);
});

test('manual_refresh_forgets_missing_roots_and_detached_roots', async () => {
	const files = await loaded(state([folder, other]));
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/lib', '/lib');
	files.openTab('/lib/a.md');
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([{ ...folder, exists: false }]));
	vi.mocked(api.listSessionFileTree).mockClear();
	await files.refreshAll();
	expect(files.attachments[0].exists).toBe(false);
	expect(files.tabs).toEqual([]);
	expect(files.directories.size).toBe(0);
	expect(files.expanded.size).toBe(0);
	expect(api.listSessionFileTree).not.toHaveBeenCalled();
});

test('automatic_refresh_preserves_cached_directories_and_does_not_reload_viewers', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	const listing = files.directories.get(directoryKey('/notes', '/notes'));
	await files.refresh();
	expect(files.reloadToken).toBe(0);
	expect(files.directories.get(directoryKey('/notes', '/notes'))).toBe(listing);
	expect(api.listSessionFileTree).toHaveBeenCalledTimes(1);
});

test('failed_root_refresh_preserves_tree_and_document_and_releases_the_refresh_guard', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	vi.mocked(api.getSessionFiles).mockRejectedValueOnce(new Error('Offline'));
	await files.refreshAll();
	expect(files.error).toBe('Offline');
	expect(files.refreshing).toBe(false);
	expect(files.reloadToken).toBe(0);
	expect(files.directories.size).toBe(1);
	await files.refreshAll();
	expect(files.error).toBeNull();
	expect(files.reloadToken).toBe(1);
});

test('disposing_during_manual_refresh_drops_the_listing_and_skips_document_reload', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	let finish!: (entries: api.TreeEntry[]) => void;
	vi.mocked(api.listSessionFileTree).mockReturnValueOnce(
		new Promise((resolve) => (finish = resolve))
	);
	const refreshing = files.refreshAll();
	await vi.advanceTimersByTimeAsync(0);
	files.dispose();
	finish([{ name: 'new.txt', path: '/notes/new.txt', kind: 'file' }]);
	await refreshing;
	expect(files.reloadToken).toBe(0);
	expect(files.refreshing).toBe(false);
	expect(files.directories.get(directoryKey('/notes', '/notes'))).toEqual({
		status: 'ready',
		entries: []
	});
});

test('content_urls_bypass_viewer_caches_only_after_manual_refresh', () => {
	expect(api.sessionFileContentUrl('s1', '/notes/a.png')).toBe(
		'/api/files/sessions/s1/content?path=%2Fnotes%2Fa.png'
	);
	expect(api.sessionFileContentUrl('s1', '/notes/a.png', 2)).toBe(
		'/api/files/sessions/s1/content?path=%2Fnotes%2Fa.png&v=2'
	);
});

test('manual_refresh_wins_over_an_older_directory_listing', async () => {
	const files = await loaded();
	let finish!: (entries: api.TreeEntry[]) => void;
	vi.mocked(api.listSessionFileTree).mockReturnValueOnce(
		new Promise((resolve) => (finish = resolve))
	);
	const listing = files.toggleDir('/notes', '/notes');
	vi.mocked(api.listSessionFileTree).mockResolvedValueOnce([
		{ name: 'fresh.txt', path: '/notes/fresh.txt', kind: 'file' }
	]);
	await files.refreshAll();
	finish([]);
	await listing;
	expect(files.directories.get(directoryKey('/notes', '/notes'))).toMatchObject({
		entries: [{ name: 'fresh.txt' }]
	});
});

test('manual_refresh_drops_a_directory_detached_while_its_listing_is_pending', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([]);
	await files.toggleDir('/notes', '/notes');
	let finish!: (entries: api.TreeEntry[]) => void;
	vi.mocked(api.listSessionFileTree).mockReturnValueOnce(
		new Promise((resolve) => (finish = resolve))
	);
	const refreshing = files.refreshAll();
	await vi.advanceTimersByTimeAsync(0);
	vi.mocked(api.getSessionFiles).mockResolvedValue(state([]));
	await files.refresh();
	finish([]);
	await refreshing;
	expect(files.directories.size).toBe(0);
	expect(files.expanded.size).toBe(0);
});

test('manual_refresh_continues_when_an_automatic_root_refresh_supersedes_its_root_read', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree).mockResolvedValue([
		{ name: 'old.md', path: '/notes/old.md', kind: 'file' }
	]);
	await files.toggleDir('/notes', '/notes');

	let finishManualRoot!: (value: api.SessionFilesState) => void;
	let finishAutoRoot!: (value: api.SessionFilesState) => void;
	vi.mocked(api.getSessionFiles)
		.mockReturnValueOnce(new Promise((resolve) => (finishManualRoot = resolve)))
		.mockReturnValueOnce(new Promise((resolve) => (finishAutoRoot = resolve)));
	vi.mocked(api.listSessionFileTree).mockResolvedValueOnce([
		{ name: 'updated.md', path: '/notes/updated.md', kind: 'file' }
	]);

	const manual = files.refreshAll();
	const auto = files.refresh();
	finishManualRoot(state([folder]));
	finishAutoRoot(state([folder]));
	await Promise.all([manual, auto]);

	expect(files.reloadToken).toBe(1);
	expect(files.directories.get(directoryKey('/notes', '/notes'))).toEqual({
		status: 'ready',
		entries: [{ name: 'updated.md', path: '/notes/updated.md', kind: 'file' }]
	});
});

test('manual_refresh_forgets_expanded_subfolders_hidden_under_a_collapsed_parent', async () => {
	const files = await loaded();
	vi.mocked(api.listSessionFileTree)
		.mockResolvedValueOnce([{ name: 'sub', path: '/notes/sub', kind: 'folder' }])
		.mockResolvedValueOnce([{ name: 'deep', path: '/notes/sub/deep', kind: 'folder' }])
		.mockResolvedValueOnce([{ name: 'leaf.txt', path: '/notes/sub/deep/leaf.txt', kind: 'file' }]);
	await files.toggleDir('/notes', '/notes');
	await files.toggleDir('/notes', '/notes/sub');
	await files.toggleDir('/notes', '/notes/sub/deep');
	await files.toggleDir('/notes', '/notes/sub');

	vi.mocked(api.listSessionFileTree).mockClear();
	vi.mocked(api.listSessionFileTree).mockResolvedValueOnce([
		{ name: 'sub', path: '/notes/sub', kind: 'folder' }
	]);
	await files.refreshAll();

	expect(api.listSessionFileTree).toHaveBeenCalledTimes(1);
	expect(api.listSessionFileTree).toHaveBeenCalledWith('s1', '/notes', '', expect.any(AbortSignal));
	expect(files.expanded.has(directoryKey('/notes', '/notes/sub/deep'))).toBe(false);
	expect(files.directories.has(directoryKey('/notes', '/notes/sub/deep'))).toBe(false);
});

test('folder_mode_uses_folder_endpoints_and_persists_tabs_in_local_storage', async () => {
	localStorage.removeItem('verstehen-folder-files:f1');
	vi.mocked(api.getFolderFiles).mockResolvedValue({
		attachments: [folder],
		inherited: [shelfRoot],
		notes_collection: '/my-notes'
	});
	vi.mocked(api.listFolderTree).mockResolvedValue([
		{ name: 'a.md', path: '/notes/a.md', kind: 'file', preview: 'markdown' }
	]);
	const files = new SessionFilesController('f1', { kind: 'folder' });
	await files.load();
	expect(files.owner).toEqual({ kind: 'folder', id: 'f1' });
	expect(files.key).toBe('folder:f1');
	expect(files.collection).toBe('/my-notes');
	expect(files.inherited).toEqual([shelfRoot]);
	await files.toggleDir('/notes', '/notes');
	expect(api.listFolderTree).toHaveBeenCalledWith('f1', '/notes', '', expect.any(AbortSignal));

	files.openTab('/notes/a.md', { page: 2 });
	await vi.advanceTimersByTimeAsync(0);
	await files.flush();
	expect(api.saveSessionViewerState).not.toHaveBeenCalled();
	expect(JSON.parse(localStorage.getItem('verstehen-folder-files:f1')!)).toEqual({
		tabs: [{ path: '/notes/a.md', page: 2 }],
		active_path: '/notes/a.md',
		tree_open: true
	});

	const reopened = new SessionFilesController('f1', { kind: 'folder' });
	await reopened.load();
	expect(reopened.tabs).toEqual([{ path: '/notes/a.md', page: 2 }]);
	expect(reopened.activePath).toBe('/notes/a.md');

	vi.mocked(api.detachFolderFile).mockResolvedValue({
		attachments: [],
		inherited: [shelfRoot],
		notes_collection: '/my-notes'
	});
	vi.mocked(api.getFolderFiles).mockResolvedValue({
		attachments: [],
		inherited: [shelfRoot],
		notes_collection: '/my-notes'
	});
	await reopened.detach('/notes');
	await vi.advanceTimersByTimeAsync(0);
	await reopened.flush();
	expect(api.detachFolderFile).toHaveBeenCalledWith('f1', '/notes');
	expect(reopened.tabs).toEqual([]);
	expect(reopened.activePath).toBeNull();
	expect(api.folderFileContentUrl('f1', '/notes/a.png', 2)).toBe(
		'/api/files/folders/f1/content?path=%2Fnotes%2Fa.png&v=2'
	);
	localStorage.removeItem('verstehen-folder-files:f1');
});

/** Disposes `controller` from a method of a new object, as a closing lesson page does. */
function disposedBy(controller: { dispose(): void }): WeakRef<object> {
	const page = {
		close() {
			controller.dispose();
			return this;
		}
	};
	return new WeakRef(page.close());
}

test('a_disposed_files_controller_does_not_keep_the_page_that_closed_it', async () => {
	const controller = new SessionFilesController('s1');
	const page = disposedBy(controller);
	// A forced full GC can take seconds on a busy machine, so a poll's time limit must not bound it.
	for (let collections = 0; collections < 5 && page.deref() !== undefined; collections++)
		await cdp().send('HeapProfiler.collectGarbage');
	expect(page.deref()).toBeUndefined();
	expect(controller.sessionId).toBe('s1');
});
