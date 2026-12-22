import { createNoteInFolder, createNotesFolder } from '#lib/api/client.js';
import { directoryKey, type SessionFilesController } from './store.svelte.js';

export type NewEntryKind = 'note' | 'folder';

/** The one inline **New note** or **New folder** row a tree is showing, and its submission. */
export class FolderCreation {
	target = $state<{ root: string; directory: string; kind: NewEntryKind } | null>(null);
	name = $state('');
	error = $state('');
	private creating = false;

	constructor(
		private readonly files: SessionFilesController,
		private readonly onnote?: (path: string) => void
	) {}

	/** Shows the name row inside `directory`, expanding it first. */
	start(root: string, directory: string, kind: NewEntryKind): void {
		this.files.expanded.add(directoryKey(root, directory));
		void this.files.expandDir(root, directory);
		this.target = { root, directory, kind };
		this.name = '';
		this.error = '';
	}

	isIn(root: string, directory: string): boolean {
		return this.target?.root === root && this.target.directory === directory;
	}

	cancel(): void {
		if (this.creating) return;
		this.target = null;
		this.name = '';
		this.error = '';
	}

	/** Creates the entry; false keeps the row open with the error shown. */
	async commit(): Promise<boolean> {
		const target = this.target;
		if (!target || this.creating) return true;
		const name = this.name.trim();
		if (!name) {
			this.cancel();
			return true;
		}
		this.creating = true;
		this.error = '';
		try {
			const create = target.kind === 'note' ? createNoteInFolder : createNotesFolder;
			const owner =
				this.files.owner.kind === 'folder'
					? { folderId: this.files.owner.id }
					: this.files.owner.id;
			const path = await create(owner, target.directory, name);
			this.target = null;
			this.name = '';
			void this.files.expandDir(target.root, target.directory, true);
			if (target.kind === 'note') this.onnote?.(path);
			return true;
		} catch (cause) {
			this.error = cause instanceof Error ? cause.message : String(cause);
			return false;
		} finally {
			this.creating = false;
		}
	}
}
