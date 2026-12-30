import { ABORTED } from '#lib/abort.js';
import { goto } from '$app/navigation';
import { resolve } from '$app/paths';
import { SvelteSet } from 'svelte/reactivity';
import {
	ApiError,
	checkSyllabusCoverage,
	deleteFolderSyllabus,
	getFolderSyllabus,
	getGraph,
	getSourceDirectory,
	launchSyllabusBlock,
	listSessions,
	organizeSources,
	patchSyllabusBlock,
	saveFolderSyllabus,
	type FolderSyllabusView,
	type GraphSnapshot,
	type SessionItem,
	type SourceDirectory,
	type SyllabusBlock,
	type SyllabusBlockPatch,
	type SyllabusSaveInput
} from '#lib/api/client.js';
import { serialRead } from '#lib/graph/serial-read.js';
import { launchFailure, modelsReady, needsModelSetup, stashOpening } from '#lib/session/opening.js';
import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
import { folderSubtreeIds, toSaveBlock, type TeachingStyle } from './syllabus.js';

const REREAD_EVENTS = [
	'verstehen:syllabus-changed',
	'verstehen:graph-changed',
	'verstehen:sessions-changed'
];

/** Manages one folder's syllabus reads, edits, coverage check, and session launches. */
export class SyllabusState {
	syllabus = $state.raw<FolderSyllabusView | null | undefined>(undefined);
	directory = $state.raw<SourceDirectory>();
	graph = $state.raw<GraphSnapshot>();
	sessions = $state.raw<SessionItem[]>();
	selectedBlockId = $state<string>();
	loading = $state(false);
	missingFolder = $state(false);
	failure = $state('');
	actionError = $state('');
	checkingCoverage = $state(false);
	launching = $state<string>();
	setup = $state(false);

	private folderId = '';
	private folderToken = 0;
	private lifetime = new AbortController();
	private readAbort: AbortController | undefined;
	private requestSeq = 0;

	readonly folder = $derived(
		this.directory?.organization.folders?.find((item) => item.id === this.folderId)
	);

	readonly folderInstructions = $derived(this.folder?.instructions?.trim() || null);

	readonly resolvedFolderName = $derived.by(() => {
		if (this.syllabus?.folder_name) return this.syllabus.folder_name;
		return this.folder?.name;
	});

	readonly folderName = $derived(this.resolvedFolderName ?? this.folderId);

	readonly selectedBlock = $derived.by(() => {
		const blocks = this.syllabus?.blocks ?? [];
		if (!blocks.length) return undefined;
		return blocks.find((block) => block.id === this.selectedBlockId) ?? blocks[0];
	});

	readonly folderSessionIds = $derived.by(() => {
		const org = this.directory?.organization;
		if (!org || !this.folderId) return new SvelteSet<string>();
		const subtree = folderSubtreeIds(org, this.folderId);
		const ids = new SvelteSet<string>();
		for (const [sourceId, placement] of Object.entries(org.placements ?? {})) {
			if (placement?.folder_id && subtree.has(placement.folder_id)) ids.add(sourceId);
		}
		return ids;
	});

	constructor(folderId: string) {
		this.folderId = folderId;
		const reread = serialRead(() => this.read());
		const listener = (event: Event) => {
			if (event.type === 'verstehen:syllabus-changed') {
				const detail = (event as CustomEvent<string>).detail;
				if (detail && detail !== this.folderId) return;
			}
			void reread();
		};
		for (const name of REREAD_EVENTS) window.addEventListener(name, listener);
		this.lifetime.signal.addEventListener('abort', () => {
			for (const name of REREAD_EVENTS) window.removeEventListener(name, listener);
		});
		void this.read();
	}

	selectFolder(folderId: string): void {
		if (folderId === this.folderId) return;
		this.folderId = folderId;
		this.folderToken++;
		this.syllabus = undefined;
		this.selectedBlockId = undefined;
		this.missingFolder = false;
		this.failure = '';
		this.actionError = '';
		this.checkingCoverage = false;
		this.launching = undefined;
		void this.read();
	}

	selectBlock(blockId: string | undefined): void {
		this.selectedBlockId = blockId;
	}

	retry(): void {
		void this.read();
	}

	clearActionError(): void {
		this.actionError = '';
	}

	dispose(): void {
		this.folderToken++;
		this.lifetime.abort(ABORTED);
		this.readAbort?.abort(ABORTED);
	}

	private announceChanged(folderId: string = this.folderId): void {
		window.dispatchEvent(new CustomEvent('verstehen:syllabus-changed', { detail: folderId }));
	}

	private applyView(view: FolderSyllabusView | null): void {
		this.syllabus = view;
		const blocks = view?.blocks ?? [];
		if (!blocks.length) {
			this.selectedBlockId = undefined;
		} else if (
			!this.selectedBlockId ||
			!blocks.some((block) => block.id === this.selectedBlockId)
		) {
			this.selectedBlockId = blocks[0].id;
		}
	}

	private async read(): Promise<void> {
		if (!this.folderId) return;
		const seq = ++this.requestSeq;
		this.readAbort?.abort(ABORTED);
		const abort = (this.readAbort = new AbortController());
		this.loading = true;
		try {
			const [syllabus, directory] = await Promise.all([
				getFolderSyllabus(this.folderId, abort.signal),
				getSourceDirectory(abort.signal).catch(() => this.directory)
			]);
			if (seq !== this.requestSeq || abort.signal.aborted) return;
			this.directory = directory;
			this.applyView(syllabus);
			this.missingFolder = false;
			this.failure = '';
		} catch (cause) {
			if (seq !== this.requestSeq || abort.signal.aborted) return;
			if (cause instanceof ApiError && cause.status === 404) {
				this.syllabus = null;
				this.missingFolder = true;
				this.failure = '';
			} else {
				this.failure = cause instanceof Error ? cause.message : String(cause);
			}
		} finally {
			if (seq === this.requestSeq) this.loading = false;
		}
	}

	async loadPickerData(): Promise<void> {
		const signal = this.lifetime.signal;
		const [graph, sessions, directory] = await Promise.all([
			getGraph(signal).catch(() => this.graph),
			listSessions(signal).catch(() => this.sessions),
			getSourceDirectory(signal).catch(() => this.directory)
		]);
		if (signal.aborted) return;
		this.graph = graph;
		this.sessions = sessions;
		this.directory = directory;
	}

	async saveFolderInstructions(instructions: string): Promise<void> {
		const folderId = this.folderId;
		const token = this.folderToken;
		const directory = await organizeSources({
			action: 'set-folder-instructions',
			id: folderId,
			instructions
		});
		window.dispatchEvent(new Event('verstehen:graph-changed'));
		if (token !== this.folderToken) return;
		this.directory = directory;
	}

	async saveSyllabus(input: SyllabusSaveInput): Promise<boolean> {
		const folderId = this.folderId;
		const token = this.folderToken;
		this.actionError = '';
		try {
			const saved = await saveFolderSyllabus(folderId, input);
			this.announceChanged(folderId);
			if (token !== this.folderToken) return false;
			this.applyView(saved);
			return true;
		} catch (cause) {
			if (token === this.folderToken) {
				this.actionError = cause instanceof Error ? cause.message : String(cause);
			}
			return false;
		}
	}

	async deleteSyllabus(): Promise<boolean> {
		const folderId = this.folderId;
		const token = this.folderToken;
		this.actionError = '';
		try {
			await deleteFolderSyllabus(folderId);
			this.announceChanged(folderId);
			if (token !== this.folderToken) return false;
			this.applyView(null);
			return true;
		} catch (cause) {
			if (token === this.folderToken) {
				this.actionError = cause instanceof Error ? cause.message : String(cause);
			}
			return false;
		}
	}

	async saveBlocks(blocks: SyllabusBlock[], selectId?: string): Promise<boolean> {
		const current = this.syllabus;
		if (!current) return false;
		const ok = await this.saveSyllabus({
			title: current.title,
			description: current.description ?? null,
			exam_date: current.exam_date ?? null,
			teaching_style: current.teaching_style ?? 'first_principles',
			blocks
		});
		if (ok && selectId) this.selectedBlockId = selectId;
		return ok;
	}

	async setTeachingStyle(style: TeachingStyle): Promise<boolean> {
		const current = this.syllabus;
		if (!current) return false;
		if ((current.teaching_style ?? 'first_principles') === style) return true;
		return this.saveSyllabus({
			title: current.title,
			description: current.description ?? null,
			exam_date: current.exam_date ?? null,
			teaching_style: style,
			blocks: (current.blocks ?? []).map(toSaveBlock)
		});
	}

	async addBlock(block: SyllabusBlock): Promise<boolean> {
		const current = this.syllabus;
		if (!current) return false;
		const blocks = [...(current.blocks ?? []).map(toSaveBlock), block];
		return this.saveBlocks(blocks, block.id);
	}

	async deleteBlock(blockId: string): Promise<boolean> {
		const current = this.syllabus;
		if (!current) return false;
		const remaining = (current.blocks ?? [])
			.filter((block) => block.id !== blockId)
			.map((block) => {
				const copy = toSaveBlock(block);
				copy.depends_on = (copy.depends_on ?? []).filter((dep) => dep !== blockId);
				return copy;
			});
		const ok = await this.saveBlocks(remaining);
		if (ok && this.selectedBlockId === blockId) {
			this.selectedBlockId = this.syllabus?.blocks?.[0]?.id;
		}
		return ok;
	}

	async updateBlock(blockId: string, patch: SyllabusBlockPatch): Promise<boolean> {
		const folderId = this.folderId;
		const token = this.folderToken;
		this.actionError = '';
		try {
			const updated = await patchSyllabusBlock(folderId, blockId, patch);
			this.announceChanged(folderId);
			if (token !== this.folderToken) return false;
			this.applyView(updated);
			return true;
		} catch (cause) {
			if (token === this.folderToken) {
				this.actionError = cause instanceof Error ? cause.message : String(cause);
			}
			return false;
		}
	}

	async checkCoverage(): Promise<void> {
		if (this.checkingCoverage) return;
		const folderId = this.folderId;
		const token = this.folderToken;
		this.checkingCoverage = true;
		this.actionError = '';
		try {
			if (!(await modelsReady())) {
				if (token === this.folderToken) this.setup = true;
				return;
			}
			if (token !== this.folderToken) return;
			const updated = await checkSyllabusCoverage(folderId);
			this.announceChanged(folderId);
			if (token !== this.folderToken) return;
			this.applyView(updated);
		} catch (cause) {
			if (token === this.folderToken) {
				if (needsModelSetup(cause)) this.setup = true;
				else this.actionError = cause instanceof Error ? cause.message : String(cause);
			}
		} finally {
			if (token === this.folderToken) this.checkingCoverage = false;
		}
	}

	async launch(
		blockId: string,
		kind: 'teach' | 'practice',
		objective?: string,
		isCurrent: () => boolean = () => true
	): Promise<void> {
		if (this.launching) return;
		const folderId = this.folderId;
		const token = this.folderToken;
		const launchKey = `${blockId}:${kind}:${objective ?? ''}`;
		this.launching = launchKey;
		this.actionError = '';
		try {
			if (!(await modelsReady())) {
				if (token === this.folderToken) this.setup = true;
				return;
			}
			if (token !== this.folderToken) return;
			const result = await launchSyllabusBlock(folderId, blockId, {
				kind,
				...(objective ? { objective } : {})
			});
			this.announceChanged(folderId);
			stashOpening(result.session_id, result.opening_prompt, false, result.coverage_warning);
			sessionKindFilter.created(result.kind);
			if (token !== this.folderToken) return;
			this.applyView(result.syllabus);
			if (isCurrent()) await goto(resolve('/(lesson)/session/[id]', { id: result.session_id }));
		} catch (cause) {
			if (token === this.folderToken) {
				if (needsModelSetup(cause)) this.setup = true;
				else this.actionError = launchFailure(cause);
			}
		} finally {
			if (token === this.folderToken) this.launching = undefined;
		}
	}
}
