import { ABORTED } from '#lib/abort.js';
import {
	deleteFolder,
	getSourceDirectory,
	organizeSources,
	type DeleteMode,
	type FolderDeleted,
	type FolderDeletionScope,
	type OrganizationAction,
	type SourceDirectory
} from '#lib/api/client.js';

const REREAD_EVENTS = ['verstehen:graph-changed', 'verstehen:sessions-changed'];

/** The sidebar's source organization: edits are queued and end in a fresh read; a failed read keeps the last one. */
export class SourceDirectoryReader {
	directory = $state.raw<SourceDirectory>();
	failure = $state('');

	private lifetime = new AbortController();
	private edits: Promise<unknown> = Promise.resolve();
	private request = 0;

	constructor() {
		const reread = () => void this.read();
		for (const name of REREAD_EVENTS) window.addEventListener(name, reread);
		this.lifetime.signal.addEventListener('abort', () => {
			for (const name of REREAD_EVENTS) window.removeEventListener(name, reread);
		});
		void this.read();
	}

	/** Resolves with the id of a created folder. */
	change(action: OrganizationAction): Promise<string | undefined> {
		return this.queue(async () => {
			try {
				return (await organizeSources(action)).created_folder_id ?? undefined;
			} finally {
				await this.read();
			}
		});
	}

	/** Removes a folder with everything below it, or none of it if a source sits anywhere inside. */
	removeFolderTree(id: string): Promise<void> {
		return this.change({ action: 'delete-folder-tree', id }).then(() => {});
	}

	/** Deletes a folder subtree and its sessions, moving any imported notes up to the parent. */
	removeFolder(id: string, mode: DeleteMode, scope: FolderDeletionScope): Promise<FolderDeleted> {
		return this.queue(async () => {
			try {
				return await deleteFolder(id, mode, scope);
			} finally {
				await this.read();
			}
		});
	}

	clearFailure(): void {
		this.failure = '';
	}

	dispose(): void {
		this.lifetime.abort(ABORTED);
	}

	private async read(): Promise<void> {
		const request = ++this.request;
		try {
			const directory = await getSourceDirectory(this.lifetime.signal);
			if (request === this.request) this.directory = directory;
		} catch {
			/* The last good directory stays on screen. */
		}
	}

	private queue<T>(edit: () => Promise<T>): Promise<T> {
		const run = this.edits.catch(() => {}).then(edit);
		this.edits = run;
		return run.then(
			(result) => {
				this.failure = '';
				return result;
			},
			(cause: unknown) => {
				this.failure = (cause as Error).message;
				throw cause;
			}
		);
	}
}
