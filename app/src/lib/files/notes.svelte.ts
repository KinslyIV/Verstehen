import { ABORTED } from '#lib/abort.js';
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import {
	ApiError,
	extractNote,
	getSessionNotes,
	pickNewNote,
	pickNote,
	readNote,
	saveNoteImage,
	saveSessionNotes,
	writeNote,
	type NoteItem
} from '#lib/api/client.js';
import { repairNote } from './repair-note.js';

export const MAX_OPEN_NOTES = 12;
const AUTOSAVE_DELAY_MS = 800;

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** One open note's text as the editor has it, and the version on disk it was loaded from. */
export class NoteDraft {
	status = $state<'loading' | 'ready' | 'error'>('loading');
	text = $state('');
	savedText = $state('');
	/** Bumped when the text is replaced from disk, so the editor remounts with it. */
	revision = $state(0);
	saving = $state(false);
	conflict = $state(false);
	error = $state<string | null>(null);
	version: string | null = null;
	/** Puts an image at the open editor's cursor; unset or false while no editor can take it. */
	insertInEditor: ((src: string) => boolean) | undefined;
	readonly dirty = $derived(this.status === 'ready' && this.text !== this.savedText);
	private timer: ReturnType<typeof setTimeout> | undefined;
	private chain: Promise<void> = Promise.resolve();
	private generation = 0;

	constructor(readonly path: string) {}

	/** Loads the note from disk, replacing the editor's text and saving any repair it needed. */
	async load(): Promise<void> {
		const generation = ++this.generation;
		try {
			const content = await readNote(this.path);
			if (generation !== this.generation) return;
			const text = repairNote(content.text);
			const changed = this.status !== 'ready' || text !== this.text;
			this.version = content.version;
			this.text = text;
			this.savedText = content.text;
			this.conflict = false;
			this.error = null;
			this.status = 'ready';
			if (changed) this.revision++;
			if (this.dirty) void this.save();
		} catch (cause) {
			if (generation !== this.generation) return;
			this.error = messageOf(cause);
			if (this.status === 'loading') this.status = 'error';
		}
	}

	edit(text: string): void {
		this.generation++;
		this.text = text;
		clearTimeout(this.timer);
		this.timer = setTimeout(() => void this.save(), AUTOSAVE_DELAY_MS);
	}

	/** Adds an image at the open editor's cursor, else as the note's last block. */
	insertImage(src: string): void {
		if (this.insertInEditor?.(src)) return;
		const body = this.text.trimEnd();
		this.edit(`${body ? `${body}\n\n` : ''}![](${src})\n`);
		this.revision++;
	}

	/** Saves pending text now; saves never overlap and never overwrite an outside change. */
	save(): Promise<void> {
		clearTimeout(this.timer);
		this.chain = this.chain.then(async () => {
			if (!this.dirty || this.conflict) return;
			const text = this.text;
			this.saving = true;
			try {
				this.version = await writeNote(this.path, text, this.version);
				this.savedText = text;
				this.error = null;
			} catch (cause) {
				if (cause instanceof ApiError && cause.code === 'note_changed') this.conflict = true;
				else this.error = messageOf(cause);
			} finally {
				this.saving = false;
			}
		});
		return this.chain;
	}

	/** Resolves a conflict by saving the editor's text over the version now on disk. */
	async keepMine(): Promise<void> {
		try {
			this.version = (await readNote(this.path)).version;
		} catch (cause) {
			if (!(cause instanceof ApiError && cause.status === 404)) {
				this.error = messageOf(cause);
				return;
			}
			this.version = null;
		}
		this.conflict = false;
		await this.save();
	}

	dispose(): void {
		clearTimeout(this.timer);
	}
}

/** Every session's notes controller that is alive, so a collection move can settle and reload them. */
const liveNotes = new SvelteSet<SessionNotesController>();

/** Saves every open note in every session; false when one still has unsaved changes. */
export async function settleOpenNotes(): Promise<boolean> {
	await Promise.all([...liveNotes].map((notes) => notes.flush()));
	return [...liveNotes].every((notes) => !notes.pendingDraft);
}

export const NOTES_COLLECTION_CHANGED = 'verstehen:notes-collection-changed';

/** Re-reads every session's notes folders; open tabs and unsaved drafts stay as they are. */
export function refreshNotesFolders(): void {
	window.dispatchEvent(new Event(NOTES_COLLECTION_CHANGED));
}

const FOLDER_NOTES_PREFIX = 'verstehen-folder-notes:';

function remapPrefix(path: string, oldRoot: string, newRoot: string): string {
	const cleanOld = oldRoot.replace(/[\\/]+$/, '');
	const cleanNew = newRoot.replace(/[\\/]+$/, '');
	if (!cleanOld || cleanOld === cleanNew) return path;
	if (path === cleanOld) return cleanNew;
	if (path.startsWith(`${cleanOld}/`) || path.startsWith(`${cleanOld}\\`)) {
		return cleanNew + path.slice(cleanOld.length);
	}
	return path;
}

/** Rewrites persisted folder note tabs after moving the My notes directory. */
export function remapFolderNotePaths(oldRoot: string, newRoot: string): void {
	if (!oldRoot || oldRoot === newRoot) return;
	try {
		for (let i = 0; i < localStorage.length; i++) {
			const key = localStorage.key(i);
			if (!key?.startsWith(FOLDER_NOTES_PREFIX)) continue;
			const raw = localStorage.getItem(key);
			if (!raw) continue;
			const parsed = JSON.parse(raw) as { paths?: unknown; active_path?: unknown };
			if (!Array.isArray(parsed.paths)) continue;
			let changed = false;
			const paths = parsed.paths.map((item) => {
				if (typeof item !== 'string') return item;
				const mapped = remapPrefix(item, oldRoot, newRoot);
				if (mapped !== item) changed = true;
				return mapped;
			});
			const active =
				typeof parsed.active_path === 'string'
					? remapPrefix(parsed.active_path, oldRoot, newRoot)
					: parsed.active_path;
			if (active !== parsed.active_path) changed = true;
			if (changed) localStorage.setItem(key, JSON.stringify({ paths, active_path: active }));
		}
	} catch {
		// Ignore storage errors when remapping folder note paths.
	}
}

/** Re-reads every session's open notes and folders after a move re-pointed the open notes. */
export function reloadOpenNotes(): void {
	for (const notes of liveNotes) void notes.reload();
	refreshNotesFolders();
}

export type ExtractState =
	| { status: 'running' }
	| { status: 'done'; message: string }
	| { status: 'failed'; message: string };

export type NoteControllerOwner = { kind: 'session' | 'folder'; id: string };

/** One session's or folder's open notes and active note; drafts outlive tab switches.
 * Note text lives on disk and is shared by every owner that opens the same path.
 */
export class SessionNotesController {
	readonly owner: NoteControllerOwner;
	notes = $state.raw<NoteItem[]>([]);
	activePath = $state<string | null>(null);
	loaded = $state(false);
	busy = $state(false);
	error = $state<string | null>(null);
	extract = $state<ExtractState | null>(null);
	treeOpen = $state(true);
	narrowTreeOpen = $state<boolean>();
	readonly drafts = new SvelteMap<string, NoteDraft>();
	private loading: Promise<void> | undefined;
	private stateChain: Promise<void> = Promise.resolve();
	private lifetime = new AbortController();

	private readonly flushOnHide = () => void this.flush();

	constructor(
		readonly sessionId: string,
		options: { kind?: 'session' | 'folder' } = {}
	) {
		this.owner = { kind: options.kind ?? 'session', id: sessionId };
		window.addEventListener('pagehide', this.flushOnHide);
		liveNotes.add(this);
	}

	get key(): string {
		return `${this.owner.kind}:${this.owner.id}`;
	}

	private get storageKey(): string {
		return `${FOLDER_NOTES_PREFIX}${this.owner.id}`;
	}

	private toNoteItem(path: string): NoteItem {
		return { path, name: path.split(/[\\/]/).at(-1) || path, exists: true };
	}

	private readLocalState(): { paths: string[]; active_path: string | null } {
		try {
			const raw = localStorage.getItem(this.storageKey);
			if (!raw) return { paths: [], active_path: null };
			const parsed = JSON.parse(raw) as { paths?: unknown; active_path?: unknown };
			const paths = Array.isArray(parsed.paths)
				? parsed.paths.filter((item): item is string => typeof item === 'string')
				: [];
			const active_path =
				typeof parsed.active_path === 'string' && paths.includes(parsed.active_path)
					? parsed.active_path
					: (paths[0] ?? null);
			return { paths, active_path };
		} catch {
			return { paths: [], active_path: null };
		}
	}

	private writeLocalState(paths: string[], active_path: string | null): void {
		try {
			localStorage.setItem(this.storageKey, JSON.stringify({ paths, active_path }));
		} catch {
			// Ignore storage errors in folder mode.
		}
	}

	get active(): NoteDraft | undefined {
		return this.activePath ? this.drafts.get(this.activePath) : undefined;
	}

	load(): Promise<void> {
		this.loading ??= (async () => {
			try {
				if (this.owner.kind === 'folder') {
					const local = this.readLocalState();
					this.notes = local.paths.map((path) => this.toNoteItem(path));
					this.activePath = local.active_path;
					this.loaded = true;
					this.showActive();
					return;
				}
				const state = await getSessionNotes(this.owner.id, this.lifetime.signal);
				this.notes = state.notes;
				this.activePath = state.active_path ?? null;
				this.loaded = true;
				this.showActive();
			} catch (cause) {
				if (this.lifetime.signal.aborted) return;
				this.loading = undefined;
				this.error = messageOf(cause);
			}
		})();
		return this.loading;
	}

	openNote(): Promise<void> {
		return this.guarded(async () => {
			const path = await pickNote();
			if (path) await this.open(path);
		});
	}

	newNote(oncreated: (path: string) => void): Promise<void> {
		return this.guarded(async () => {
			const path = await pickNewNote();
			if (!path) return;
			oncreated(path);
			await this.open(path);
		});
	}

	/** Opens a note path (from a dialog or **Edit in Notes**) and makes it active. */
	async open(path: string): Promise<void> {
		if (this.lifetime.signal.aborted) return;
		await this.load();
		if (this.lifetime.signal.aborted) return;
		await this.active?.save();
		if (this.lifetime.signal.aborted) return;
		let paths = this.notes.map((note) => note.path);
		if (!paths.includes(path)) {
			if (paths.length >= MAX_OPEN_NOTES) {
				const oldest = paths.find((candidate) => candidate !== this.activePath) ?? paths[0];
				await this.drafts.get(oldest)?.save();
				if (this.drafts.get(oldest)?.dirty) {
					this.error = 'Save or reload the oldest note before opening another.';
					return;
				}
				this.drafts.delete(oldest);
				paths = paths.filter((candidate) => candidate !== oldest);
			}
			paths = [...paths, path];
		}
		await this.saveState(paths, path);
		this.narrowTreeOpen = false;
		this.showActive();
	}

	async activate(path: string): Promise<void> {
		this.narrowTreeOpen = false;
		if (path === this.activePath) return;
		await this.active?.save();
		this.activePath = path;
		this.showActive();
		await this.saveState(
			this.notes.map((note) => note.path),
			path
		);
	}

	/** Closes the tab after saving pending text; the file stays on disk. */
	async close(path: string): Promise<void> {
		const draft = this.drafts.get(path);
		await draft?.save();
		if (draft?.dirty) {
			this.error = `${draft.path.split('/').at(-1)} has unsaved changes; resolve them before closing.`;
			return;
		}
		draft?.dispose();
		this.drafts.delete(path);
		const paths = this.notes.map((note) => note.path);
		const index = paths.indexOf(path);
		const remaining = paths.filter((candidate) => candidate !== path);
		const active =
			this.activePath === path ? (remaining[index] ?? remaining.at(-1) ?? null) : this.activePath;
		if (!remaining.length) this.narrowTreeOpen = undefined;
		await this.saveState(remaining, active);
		this.showActive();
	}

	/** Saves images beside the active note and adds them to it; false when no note is open. */
	async insertImages(files: File[]): Promise<boolean> {
		await this.load();
		const draft = this.active;
		if (!draft) return false;
		if (draft.status === 'loading') await draft.load();
		const stillOpen = () =>
			!this.lifetime.signal.aborted &&
			this.drafts.get(draft.path) === draft &&
			draft.status === 'ready';
		if (!stillOpen()) return false;
		const sources: string[] = [];
		for (const file of files) {
			sources.push(await saveNoteImage(draft.path, file));
			if (!stillOpen()) return false;
		}
		for (const src of sources) draft.insertImage(src);
		return true;
	}

	/** Extracts the active note as saved on disk; never runs on its own. */
	async extractActive(): Promise<void> {
		const draft = this.active;
		if (!draft || this.extract?.status === 'running') return;
		await draft.save();
		if (draft.dirty || draft.conflict) {
			this.extract = { status: 'failed', message: 'Save the note before extracting it.' };
			return;
		}
		this.extract = { status: 'running' };
		try {
			const result =
				this.owner.kind === 'folder'
					? await extractNote(draft.path, { folderId: this.owner.id })
					: await extractNote(draft.path, { sessionId: this.owner.id });
			const ideas = result.stats?.nodes ?? 0;
			this.extract = result.ok
				? {
						status: 'done',
						message: `Extracted ${ideas} ${ideas === 1 ? 'idea' : 'ideas'} into the knowledge graph.`
					}
				: { status: 'failed', message: result.error ?? 'Extraction failed.' };
		} catch (cause) {
			this.extract = { status: 'failed', message: messageOf(cause) };
		}
	}

	dismissExtract(): void {
		if (this.extract?.status !== 'running') this.extract = null;
	}

	get pendingDraft(): NoteDraft | undefined {
		return [...this.drafts.values()].find((draft) => draft.dirty || draft.saving);
	}

	/** Reveal an unresolved draft instead of dropping it when leaving the session. */
	async prepareToLeave(): Promise<boolean> {
		await this.flush();
		const pending = this.pendingDraft;
		if (!pending) return true;
		if (pending.path !== this.activePath) await this.activate(pending.path);
		return false;
	}

	/** Saves every pending draft; used before the session controller goes away. */
	flush(): Promise<void> {
		return Promise.all([...this.drafts.values()].map((draft) => draft.save())).then(() => {});
	}

	/** Reloads the open notes from the server; only called once every draft is saved. */
	async reload(): Promise<void> {
		for (const draft of this.drafts.values()) draft.dispose();
		this.drafts.clear();
		this.loading = undefined;
		await this.load();
	}

	dispose(): void {
		liveNotes.delete(this);
		window.removeEventListener('pagehide', this.flushOnHide);
		void this.flush().then(() => {
			for (const draft of this.drafts.values()) draft.dispose();
		});
		this.lifetime.abort(ABORTED);
	}

	/** Loads the active note, or re-reads it from disk when it has no pending edits. */
	private showActive(): void {
		if (!this.activePath) return;
		const draft = this.drafts.get(this.activePath);
		if (!draft) {
			const created = new NoteDraft(this.activePath);
			this.drafts.set(this.activePath, created);
			void created.load();
		} else if (draft.status !== 'loading' && !draft.dirty && !draft.saving && !draft.conflict)
			void draft.load();
	}

	private saveState(paths: string[], activePath: string | null): Promise<void> {
		this.stateChain = this.stateChain.then(async () => {
			try {
				if (this.owner.kind === 'folder') {
					this.writeLocalState(paths, activePath);
					this.notes = paths.map((path) => this.toNoteItem(path));
					this.activePath = activePath;
					return;
				}
				const saved = await saveSessionNotes(this.owner.id, {
					paths,
					active_path: activePath
				});
				this.notes = saved.notes;
				this.activePath = saved.active_path ?? null;
			} catch (cause) {
				this.error = messageOf(cause);
			}
		});
		return this.stateChain;
	}

	private async guarded(action: () => Promise<void>): Promise<void> {
		this.busy = true;
		this.error = null;
		try {
			await action();
		} catch (cause) {
			this.error = messageOf(cause);
		} finally {
			this.busy = false;
		}
	}
}
