import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import {
	attachSessionFiles,
	detachSessionFile,
	getSessionFiles,
	listSessionFileTree,
	pickSessionFiles,
	pickSessionFolder,
	saveSessionViewerState,
	type AttachedItem,
	type InheritedItem,
	type OpenFileTab,
	type SessionFilesState,
	type TreeEntry
} from '#lib/api/client.js';
import { fileName, isInsideRoots } from './preview.js';

export const MAX_OPEN_TABS = 12;
const SAVE_DELAY_MS = 300;

export type DirectoryState =
	| { status: 'loading' }
	| { status: 'ready'; entries: TreeEntry[] }
	| { status: 'error'; message: string };

/** The key of a directory listing or its expansion: the same path under two roots is two entries. */
export const directoryKey = (root: string, directory: string) => `${root}\0${directory}`;

export type TabPosition = Partial<Pick<OpenFileTab, 'page' | 'zoom' | 'scroll_top'>>;

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** One session's attached files, lazy directory cache, open tabs, and debounced viewer-state saves.
 * It lives on the session controller so it survives right-panel tab switches.
 */
export class SessionFilesController {
	attachments = $state.raw<AttachedItem[]>([]);
	/** Roots read live from the session's folder chain; they cannot be detached here. */
	inherited = $state.raw<InheritedItem[]>([]);
	tabs = $state.raw<OpenFileTab[]>([]);
	activePath = $state<string | null>(null);
	treeOpen = $state(true);
	loaded = $state(false);
	busy = $state(false);
	refreshing = $state(false);
	reloadToken = $state(0);
	private busyCount = 0;
	error = $state<string | null>(null);
	notice = $state<string | null>(null);
	/** Bumped whenever a page jump is requested for `jump.path`. */
	jump = $state.raw<{ path: string; page: number; token: number } | null>(null);
	readonly directories = new SvelteMap<string, DirectoryState>();
	readonly expanded = new SvelteSet<string>();
	private loading: Promise<void> | undefined;
	/** Counts root reads, so a slower, older read is discarded. */
	private rootRequests = 0;
	private latestRootRefresh: Promise<boolean> | undefined;
	private directoryRequests = new SvelteMap<string, symbol>();
	private dirty = false;
	private lastSaveError: string | null = null;
	private refreshError: string | null = null;
	private saveChain: Promise<void> = Promise.resolve();
	private saveTimer: ReturnType<typeof setTimeout> | undefined;
	private jumpToken = 0;
	private lifetime = new AbortController();

	constructor(readonly sessionId: string) {}

	/** Loads the saved attachments and viewer state once. */
	load(): Promise<void> {
		this.loading ??= this.fetchState();
		return this.loading;
	}

	private async fetchState(): Promise<void> {
		try {
			const state = await getSessionFiles(this.sessionId, this.lifetime.signal);
			this.attachments = state.attachments;
			this.inherited = state.inherited;
			this.adoptViewerState(state);
			this.loaded = true;
		} catch (cause) {
			if (this.lifetime.signal.aborted) return;
			this.loading = undefined;
			this.error = messageOf(cause);
		}
	}

	/** Re-reads the roots after a folder, placement, or attachment change elsewhere. */
	async refresh(): Promise<void> {
		await this.refreshRoots();
	}

	private async refreshRoots(): Promise<boolean> {
		if (!this.loaded) {
			await this.load();
			return this.loaded && !this.lifetime.signal.aborted;
		}
		const request = ++this.rootRequests;
		const run = (async () => {
			try {
				const state = await getSessionFiles(this.sessionId, this.lifetime.signal);
				if (this.lifetime.signal.aborted) return false;
				if (request !== this.rootRequests) return (await this.latestRootRefresh) ?? false;
				this.attachments = state.attachments;
				this.inherited = state.inherited;
				this.dropTabsOutsideRoots();
				this.forgetDirectoriesOutsideRoots();
				if (this.refreshError && this.error === this.refreshError) this.error = null;
				this.refreshError = null;
				return true;
			} catch (cause) {
				if (this.lifetime.signal.aborted) return false;
				if (request !== this.rootRequests) return (await this.latestRootRefresh) ?? false;
				this.error = this.refreshError = messageOf(cause);
				return false;
			}
		})();
		this.latestRootRefresh = run;
		return run;
	}

	/** Re-reads roots, expanded folders, and the active document after an explicit refresh. */
	async refreshAll(): Promise<void> {
		if (this.refreshing || this.busy) return;
		this.refreshing = true;
		try {
			if (!(await this.refreshRoots())) return;
			for (const root of this.roots) {
				if (!root.exists) this.forgetDirectory(root.path, root.path);
			}
			for (const key of [...this.expanded]) {
				const [root, directory] = key.split('\0');
				if (!this.isVisibleDirectory(root, directory)) this.forgetDirectory(root, directory);
			}
			for (const key of this.directories.keys()) {
				if (!this.expanded.has(key)) this.directories.delete(key);
			}
			const expanded = [...this.expanded].sort((a, b) => a.length - b.length);
			for (const key of expanded) {
				if (this.lifetime.signal.aborted) return;
				const [root, directory] = key.split('\0');
				if (!this.expanded.has(key) || !this.hasRoot(root)) continue;
				await this.expandDir(root, directory, true);
				const listing = this.directories.get(key);
				if (listing?.status !== 'ready') continue;
				for (const childKey of [...this.expanded]) {
					const [childRoot, child] = childKey.split('\0');
					if (childRoot !== root || !child.startsWith(`${directory}/`)) continue;
					const next = child.slice(directory.length + 1).split('/')[0];
					if (
						!listing.entries.some(
							(entry) => entry.kind === 'folder' && entry.path === `${directory}/${next}`
						)
					)
						this.forgetDirectory(root, child);
				}
			}
			if (!this.lifetime.signal.aborted) this.reloadToken++;
		} finally {
			this.refreshing = false;
		}
	}

	private isVisibleDirectory(root: string, directory: string): boolean {
		let current = directory;
		while (current !== root) {
			const slash = current.lastIndexOf('/');
			if (slash < 0 || (root !== '/' && slash < root.length)) return false;
			current = current.slice(0, slash) || '/';
			if (!this.expanded.has(directoryKey(root, current))) return false;
		}
		return true;
	}

	private forgetDirectory(root: string, directory: string): void {
		const prefix = directoryKey(root, directory);
		for (const key of new SvelteSet([...this.expanded, ...this.directories.keys()])) {
			if (key === prefix || key.startsWith(`${prefix}/`)) {
				this.expanded.delete(key);
				this.directories.delete(key);
			}
		}
	}

	private get roots(): (AttachedItem | InheritedItem)[] {
		return [...this.attachments, ...this.inherited];
	}

	private hasRoot(path: string): boolean {
		return this.roots.some((root) => root.path === path);
	}

	private forgetDirectoriesOutsideRoots(): void {
		const outside = (key: string) => !this.hasRoot(key.split('\0')[0]);
		for (const key of [...this.directories.keys()]) if (outside(key)) this.directories.delete(key);
		for (const key of [...this.expanded]) if (outside(key)) this.expanded.delete(key);
	}

	private dropTabsOutsideRoots(): void {
		const tabs = this.tabs.filter((tab) => isInsideRoots(tab.path, this.roots));
		if (tabs.length === this.tabs.length) return;
		this.tabs = tabs;
		if (!tabs.some((tab) => tab.path === this.activePath)) this.activePath = tabs[0]?.path ?? null;
		this.saveSoon(0);
	}

	private adoptViewerState({ viewer_state }: SessionFilesState) {
		this.tabs = (viewer_state.tabs ?? []).map((tab) => ({ ...tab }));
		this.activePath = viewer_state.active_path ?? null;
		this.treeOpen = viewer_state.tree_open;
	}

	private async guarded(action: () => Promise<void>): Promise<void> {
		this.busyCount++;
		this.busy = true;
		this.error = null;
		try {
			await action();
		} catch (cause) {
			this.error = messageOf(cause);
		} finally {
			this.busy = --this.busyCount > 0;
		}
	}

	attachFolder(): Promise<void> {
		return this.guarded(async () => {
			const path = await pickSessionFolder();
			if (path) await this.attach([path]);
		});
	}

	attachFiles(): Promise<void> {
		return this.guarded(async () => {
			const paths = await pickSessionFiles();
			if (paths.length) await this.attach(paths);
		});
	}

	private async attach(paths: string[]): Promise<void> {
		await this.load();
		const state = await attachSessionFiles(this.sessionId, paths);
		this.attachments = state.attachments;
		for (const item of state.attachments) {
			if (
				item.kind === 'folder' &&
				item.exists &&
				!this.directories.has(directoryKey(item.path, item.path))
			)
				await this.toggleDir(item.path, item.path);
		}
		await this.refresh();
	}

	detach(path: string): Promise<void> {
		return this.guarded(async () => {
			await this.flush();
			const state = await detachSessionFile(this.sessionId, path);
			this.attachments = state.attachments;
			this.tabs = this.tabs.filter((tab) => isInsideRoots(tab.path, this.roots));
			if (!this.tabs.some((tab) => tab.path === this.activePath))
				this.activePath = this.tabs[0]?.path ?? null;
			if (this.dirty || this.differsFromSaved(state.viewer_state)) this.saveSoon(0);
			this.forgetDirectoriesOutsideRoots();
			await this.refresh();
		});
	}

	/** Whether edits made while a request was in flight are missing from the server's viewer state. */
	private differsFromSaved(saved: SessionFilesState['viewer_state']): boolean {
		const tabsKey = (tabs: OpenFileTab[]) =>
			JSON.stringify(
				tabs.map((tab) => [tab.path, tab.page ?? null, tab.zoom ?? null, tab.scroll_top ?? null])
			);
		return (
			tabsKey(this.tabs) !== tabsKey(saved.tabs ?? []) ||
			this.activePath !== (saved.active_path ?? null) ||
			this.treeOpen !== saved.tree_open
		);
	}

	async expandDir(root: string, directory: string, reload = false): Promise<void> {
		const key = directoryKey(root, directory);
		if (!reload && this.directories.get(key)?.status === 'ready') return;
		if (!reload) this.directories.set(key, { status: 'loading' });
		const previous = this.directories.get(key);
		const request = Symbol();
		this.directoryRequests.set(key, request);
		const current = () =>
			!this.lifetime.signal.aborted &&
			this.roots.some((item) => item.path === root && item.exists) &&
			this.directories.get(key) === previous &&
			this.directoryRequests.get(key) === request;
		const rel = directory === root ? '' : directory.slice(root.length + 1);
		try {
			const entries = await listSessionFileTree(this.sessionId, root, rel, this.lifetime.signal);
			if (current()) this.directories.set(key, { status: 'ready', entries });
		} catch (cause) {
			if (current()) this.directories.set(key, { status: 'error', message: messageOf(cause) });
		} finally {
			if (this.directoryRequests.get(key) === request) this.directoryRequests.delete(key);
		}
	}

	async toggleDir(root: string, directory: string): Promise<void> {
		if (this.expanded.delete(directoryKey(root, directory))) return;
		this.expanded.add(directoryKey(root, directory));
		await this.expandDir(root, directory);
	}

	/** Opens or activates a file's tab, closing the oldest inactive tab at the cap. */
	openTab(path: string, options: { page?: number } = {}): void {
		const existing = this.tabs.find((tab) => tab.path === path);
		if (existing) {
			if (options.page !== undefined) existing.page = options.page;
		} else {
			let tabs = this.tabs;
			if (tabs.length >= MAX_OPEN_TABS) {
				const oldest = tabs.find((tab) => tab.path !== this.activePath) ?? tabs[0];
				tabs = tabs.filter((tab) => tab !== oldest);
			}
			this.tabs = [...tabs, { path, ...(options.page !== undefined && { page: options.page }) }];
		}
		this.activePath = path;
		this.saveSoon(0);
	}

	closeTab(path: string): void {
		const index = this.tabs.findIndex((tab) => tab.path === path);
		if (index < 0) return;
		this.tabs = this.tabs.filter((tab) => tab.path !== path);
		if (this.activePath === path)
			this.activePath = (this.tabs[index] ?? this.tabs.at(-1))?.path ?? null;
		this.saveSoon(0);
	}

	setActiveTab(path: string): void {
		if (this.activePath === path || !this.tabs.some((tab) => tab.path === path)) return;
		this.activePath = path;
		this.saveSoon(0);
	}

	setTreeOpen(open: boolean): void {
		this.treeOpen = open;
		this.saveSoon(0);
	}

	/** Records a reading position in place (no re-render) and saves it after a short pause. */
	updateTabPosition(path: string, position: TabPosition): void {
		const tab = this.tabs.find((candidate) => candidate.path === path);
		if (!tab) return;
		Object.assign(tab, position);
		this.saveSoon(SAVE_DELAY_MS);
	}

	/** Opens an attached file at a page, or explains why a citation cannot be opened. */
	async openCitation(path: string, page?: number): Promise<void> {
		await this.refresh();
		const root = this.roots.find((item) => isInsideRoots(path, [item]));
		if (!root) {
			this.notice = `${fileName(path)} is not attached to this session any more.`;
			return;
		}
		if (!root.exists) {
			this.notice = `${root.name} is no longer on disk.`;
			return;
		}
		this.notice = null;
		this.openTab(path, { page });
		if (page !== undefined) this.jump = { path, page, token: ++this.jumpToken };
	}

	dismissNotice(): void {
		this.notice = null;
	}

	private saveSoon(delay: number): void {
		if (!this.loaded) return;
		this.dirty = true;
		clearTimeout(this.saveTimer);
		this.saveTimer = setTimeout(() => void this.flush(), delay);
	}

	/** Saves the latest viewer state now; saves never overlap. */
	flush(): Promise<void> {
		clearTimeout(this.saveTimer);
		this.saveChain = this.saveChain.then(async () => {
			if (!this.dirty) return;
			this.dirty = false;
			try {
				await saveSessionViewerState(this.sessionId, {
					tabs: this.tabs,
					active_path: this.activePath,
					tree_open: this.treeOpen
				});
				if (this.lastSaveError && this.error === this.lastSaveError) this.error = null;
				this.lastSaveError = null;
			} catch (cause) {
				this.dirty = true;
				this.error = this.lastSaveError = messageOf(cause);
			}
		});
		return this.saveChain;
	}

	dispose(): void {
		void this.flush();
		this.lifetime.abort();
	}
}
