import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { cdp } from 'vitest/browser';
import * as api from '#lib/api/client.js';
import {
	NOTES_COLLECTION_CHANGED,
	SessionNotesController,
	refreshNotesFolders
} from './notes.svelte.js';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionNotes: vi.fn(),
	saveSessionNotes: vi.fn(),
	readNote: vi.fn(),
	writeNote: vi.fn(),
	saveNoteImage: vi.fn(),
	extractNote: vi.fn(),
	pickNote: vi.fn()
}));

const disk = new Map<string, string>();
const version = (text: string) => `v:${text}`;
const note = (path: string) => ({ path, name: path.split('/').at(-1)!, exists: true });

beforeEach(() => {
	vi.clearAllMocks();
	vi.useFakeTimers();
	disk.clear();
	disk.set('/n/a.md', 'A');
	disk.set('/n/b.md', 'B');
	vi.mocked(api.getSessionNotes).mockResolvedValue({ notes: [], active_path: null });
	vi.mocked(api.saveSessionNotes).mockImplementation(async (_id, state) => ({
		notes: state.paths.map(note),
		active_path: state.active_path
	}));
	vi.mocked(api.readNote).mockImplementation(async (path) => {
		const text = disk.get(path);
		if (text === undefined) throw new api.ApiError(404, undefined, 'That note no longer exists.');
		return { text, version: version(text) };
	});
	vi.mocked(api.writeNote).mockImplementation(async (path, text, base) => {
		const current = disk.get(path);
		if ((current === undefined ? null : version(current)) !== base)
			throw new api.ApiError(409, 'note_changed', 'This note changed on disk.');
		disk.set(path, text);
		return version(text);
	});
});

afterEach(() => {
	vi.useRealTimers();
});

async function opened(...paths: string[]) {
	const notes = new SessionNotesController('s1');
	for (const path of paths) await notes.open(path);
	await vi.waitFor(() => expect(notes.active?.status).toBe('ready'));
	return notes;
}

test('edits_autosave_after_a_pause_over_the_loaded_version', async () => {
	const notes = await opened('/n/a.md');
	notes.active!.edit('A edited');
	expect(api.writeNote).not.toHaveBeenCalled();
	await vi.advanceTimersByTimeAsync(800);
	expect(disk.get('/n/a.md')).toBe('A edited');
	expect(notes.active!.dirty).toBe(false);
});

test('switching_notes_saves_pending_edits_first', async () => {
	const notes = await opened('/n/a.md', '/n/b.md');
	await notes.activate('/n/a.md');
	await vi.waitFor(() => expect(notes.active?.path).toBe('/n/a.md'));
	notes.active!.edit('A typed');
	await notes.activate('/n/b.md');
	expect(disk.get('/n/a.md')).toBe('A typed');
	expect(api.saveSessionNotes).toHaveBeenLastCalledWith('s1', {
		paths: ['/n/a.md', '/n/b.md'],
		active_path: '/n/b.md'
	});
});

test('an_outside_change_is_a_conflict_that_keeps_the_edits_until_resolved', async () => {
	const notes = await opened('/n/a.md');
	const draft = notes.active!;
	disk.set('/n/a.md', 'Changed elsewhere');
	draft.edit('Mine');
	await draft.save();
	expect(draft.conflict).toBe(true);
	expect(disk.get('/n/a.md')).toBe('Changed elsewhere');
	draft.edit('Mine, more');
	await draft.save();
	expect(disk.get('/n/a.md')).toBe('Changed elsewhere');

	await draft.keepMine();
	expect(draft.conflict).toBe(false);
	expect(disk.get('/n/a.md')).toBe('Mine, more');
});

test('reloading_after_a_conflict_takes_the_text_on_disk', async () => {
	const notes = await opened('/n/a.md');
	const draft = notes.active!;
	const revision = draft.revision;
	disk.set('/n/a.md', 'Theirs');
	draft.edit('Mine');
	await draft.save();
	await draft.load();
	expect(draft.text).toBe('Theirs');
	expect(draft.conflict).toBe(false);
	expect(draft.revision).toBe(revision + 1);
});

test('a_tab_with_unsaved_edits_does_not_close_and_closing_never_touches_the_file', async () => {
	const notes = await opened('/n/a.md', '/n/b.md');
	const draft = notes.active!;
	disk.set('/n/b.md', 'Theirs');
	draft.edit('Mine');
	await notes.close('/n/b.md');
	expect(notes.notes.map((item) => item.path)).toEqual(['/n/a.md', '/n/b.md']);
	expect(notes.error).toMatch(/unsaved changes/);
	await draft.load();
	await notes.close('/n/b.md');
	expect(notes.notes.map((item) => item.path)).toEqual(['/n/a.md']);
	expect(notes.activePath).toBe('/n/a.md');
	expect(disk.get('/n/b.md')).toBe('Theirs');
});

test('opened_notes_and_the_active_note_come_back_from_the_session', async () => {
	vi.mocked(api.getSessionNotes).mockResolvedValue({
		notes: [note('/n/a.md'), note('/n/b.md')],
		active_path: '/n/b.md'
	});
	const notes = new SessionNotesController('s1');
	await notes.load();
	await vi.waitFor(() => expect(notes.active?.text).toBe('B'));
	expect(notes.notes).toHaveLength(2);
});

test('extract_saves_first_and_reports_the_result_only_when_asked', async () => {
	vi.mocked(api.extractNote).mockResolvedValue({
		request_index: 0,
		file_path: 'n/a.md',
		outcome: 'completed',
		ok: true,
		stats: { nodes: 2, chains: 0, dropped_chains: 0 }
	});
	const notes = await opened('/n/a.md');
	notes.active!.edit('A ideas');
	await vi.advanceTimersByTimeAsync(800);
	expect(api.extractNote).not.toHaveBeenCalled();
	notes.active!.edit('A more ideas');
	await notes.extractActive();
	expect(disk.get('/n/a.md')).toBe('A more ideas');
	expect(api.extractNote).toHaveBeenCalledWith('/n/a.md', { sessionId: 's1' });
	expect(notes.extract).toEqual({
		status: 'done',
		message: 'Extracted 2 ideas into the knowledge graph.'
	});
});

test('a_failed_extraction_is_reported', async () => {
	vi.mocked(api.extractNote).mockResolvedValue({
		request_index: 0,
		file_path: 'n/a.md',
		outcome: 'failed',
		ok: false,
		error: 'No extraction model is configured.'
	});
	const notes = await opened('/n/a.md');
	await notes.extractActive();
	expect(notes.extract).toEqual({
		status: 'failed',
		message: 'No extraction model is configured.'
	});
});

test('leaving_saves_recent_changes_and_reveals_any_unresolved_draft', async () => {
	const notes = await opened('/n/a.md', '/n/b.md');
	disk.set('/n/b.md', 'Changed externally');
	notes.active!.edit('Pending');
	await notes.activate('/n/a.md');
	notes.active!.edit('Saved before leaving');
	expect(await notes.prepareToLeave()).toBe(false);
	expect(disk.get('/n/a.md')).toBe('Saved before leaving');
	expect(notes.active?.conflict).toBe(true);
	expect(notes.active?.text).toBe('Pending');
	await notes.active!.keepMine();
	expect(await notes.prepareToLeave()).toBe(true);
	expect(disk.get('/n/b.md')).toBe('Pending');
});

test('typing_while_a_note_refreshes_keeps_the_new_edits', async () => {
	const notes = await opened('/n/a.md');
	const draft = notes.active!;
	const refresh = draft.load();
	draft.edit('Typed while loading');
	await refresh;
	expect(draft.text).toBe('Typed while loading');
	expect(draft.dirty).toBe(true);
	await draft.save();
	expect(disk.get('/n/a.md')).toBe('Typed while loading');
});

test('an_image_joins_the_active_note_even_before_the_notes_tab_was_opened', async () => {
	const image = new File(['png'], 'drawing.png', { type: 'image/png' });
	vi.mocked(api.saveNoteImage).mockResolvedValue('a.assets/drawing.png');
	vi.mocked(api.getSessionNotes).mockResolvedValue({
		notes: [note('/n/a.md')],
		active_path: '/n/a.md'
	});
	const notes = new SessionNotesController('s1');
	expect(await notes.insertImages([image])).toBe(true);
	expect(api.saveNoteImage).toHaveBeenCalledWith('/n/a.md', image);
	await vi.advanceTimersByTimeAsync(800);
	expect(disk.get('/n/a.md')).toBe('A\n\n![](a.assets/drawing.png)\n');
});

test('an_image_is_refused_without_an_open_note', async () => {
	const notes = new SessionNotesController('s1');
	expect(await notes.insertImages([new File(['png'], 'drawing.png')])).toBe(false);
	expect(api.saveNoteImage).not.toHaveBeenCalled();
});

test('closing_a_note_while_saving_an_image_skips_insertion_and_reports_false', async () => {
	let finishUpload!: (src: string) => void;
	vi.mocked(api.saveNoteImage).mockImplementation(
		() => new Promise<string>((resolve) => (finishUpload = resolve))
	);
	vi.mocked(api.getSessionNotes).mockResolvedValue({
		notes: [note('/n/a.md')],
		active_path: '/n/a.md'
	});
	const notes = new SessionNotesController('s1');
	const inserting = notes.insertImages([new File(['png'], 'drawing.png', { type: 'image/png' })]);
	await vi.waitFor(() => expect(finishUpload).toBeDefined());
	await notes.close('/n/a.md');
	finishUpload('a.assets/drawing.png');
	expect(await inserting).toBe(false);
	await vi.advanceTimersByTimeAsync(800);
	expect(disk.get('/n/a.md')).toBe('A');
});

test('switching_the_notes_folder_keeps_open_tabs_and_unsaved_or_failed_drafts', async () => {
	const notes = await opened('/n/a.md', '/n/b.md');
	const failed = notes.drafts.get('/n/b.md')!;
	const write = vi.mocked(api.writeNote).getMockImplementation()!;
	vi.mocked(api.writeNote).mockImplementation(async (path, text, base) => {
		if (path === '/n/b.md') throw new Error('Disk full.');
		return write(path, text, base);
	});
	failed.edit('B unsaved');
	await vi.advanceTimersByTimeAsync(800);
	expect(failed.error).toBe('Disk full.');
	await notes.activate('/n/a.md');
	const pending = notes.active!;
	pending.edit('A typing');
	const folderRefresh = vi.fn();
	window.addEventListener(NOTES_COLLECTION_CHANGED, folderRefresh);

	refreshNotesFolders();

	window.removeEventListener(NOTES_COLLECTION_CHANGED, folderRefresh);
	expect(folderRefresh).toHaveBeenCalledOnce();
	expect(notes.notes.map((item) => item.path)).toEqual(['/n/a.md', '/n/b.md']);
	expect(notes.drafts.get('/n/b.md')).toBe(failed);
	expect(failed.text).toBe('B unsaved');
	expect(failed.dirty).toBe(true);
	expect(notes.active).toBe(pending);
	expect(api.getSessionNotes).toHaveBeenCalledOnce();
	await vi.advanceTimersByTimeAsync(800);
	expect(disk.get('/n/a.md')).toBe('A typing');
});

test('folder_mode_persists_open_notes_locally_and_extracts_with_folder_id', async () => {
	localStorage.removeItem('verstehen-folder-notes:f1');
	vi.mocked(api.extractNote).mockResolvedValue({
		request_index: 0,
		file_path: '/n/a.md',
		outcome: 'completed',
		ok: true,
		stats: { nodes: 2, chains: 0, dropped_chains: 0 }
	});
	const notes = new SessionNotesController('f1', { kind: 'folder' });
	expect(notes.owner).toEqual({ kind: 'folder', id: 'f1' });
	expect(notes.key).toBe('folder:f1');
	await notes.open('/n/a.md');
	expect(api.getSessionNotes).not.toHaveBeenCalled();
	expect(api.saveSessionNotes).not.toHaveBeenCalled();
	expect(JSON.parse(localStorage.getItem('verstehen-folder-notes:f1')!)).toEqual({
		paths: ['/n/a.md'],
		active_path: '/n/a.md'
	});

	await notes.extractActive();
	expect(api.extractNote).toHaveBeenCalledWith('/n/a.md', { folderId: 'f1' });

	const reopened = new SessionNotesController('f1', { kind: 'folder' });
	await reopened.load();
	expect(reopened.notes.map((item) => item.path)).toEqual(['/n/a.md']);
	expect(reopened.activePath).toBe('/n/a.md');
	notes.dispose();
	reopened.dispose();
	localStorage.removeItem('verstehen-folder-notes:f1');
});

test('opening_a_note_with_old_blank_line_markup_saves_it_repaired', async () => {
	disk.set('/n/a.md', 'A\n\n<br />\n\nB\n');
	const notes = await opened('/n/a.md');
	expect(notes.active!.text).toBe('A\n\nB\n');
	await vi.waitFor(() => expect(disk.get('/n/a.md')).toBe('A\n\nB\n'));
	expect(notes.active!.conflict).toBe(false);
});

test('opening_a_note_that_needs_no_repair_does_not_write_it', async () => {
	await opened('/n/a.md');
	expect(api.writeNote).not.toHaveBeenCalled();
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

test('a_disposed_notes_controller_does_not_keep_the_page_that_closed_it', async () => {
	const controller = new SessionNotesController('s1');
	const page = disposedBy(controller);
	// A forced full GC can take seconds on a busy machine, so a poll's time limit must not bound it.
	for (let collections = 0; collections < 5 && page.deref() !== undefined; collections++)
		await cdp().send('HeapProfiler.collectGarbage');
	expect(page.deref()).toBeUndefined();
	expect(controller.sessionId).toBe('s1');
});
