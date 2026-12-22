<script lang="ts">
	import {
		ApiError,
		type DeleteMode,
		type FolderDeletionScope,
		type SourceFolder
	} from '#lib/api/client.js';
	import ConfirmDeleteDialog from './confirm-delete-dialog.svelte';
	import { TRACES_COPY } from './delete-copy.js';

	let {
		folder,
		scope,
		parentName,
		hasSyllabus,
		hasInstructions,
		hasAttachedFiles,
		onconfirm,
		onclose
	}: {
		folder: SourceFolder;
		scope: FolderDeletionScope;
		parentName: string | null;
		hasSyllabus: boolean;
		hasInstructions: boolean;
		hasAttachedFiles: boolean;
		onconfirm: (mode: DeleteMode) => Promise<void>;
		onclose: () => void;
	} = $props();

	let traces = $state(false);
	const subfolderCount = $derived(Math.max(0, scope.folder_ids.length - 1));
	const sessionCount = $derived(scope.chat_ids.length);
	const noteCount = $derived(scope.note_ids.length);

	const removedSummary = $derived.by(() => {
		const parts = ['this folder'];
		if (subfolderCount > 0) {
			parts.push(`${subfolderCount} ${subfolderCount === 1 ? 'subfolder' : 'subfolders'}`);
		}
		if (sessionCount > 0) {
			parts.push(`${sessionCount} ${sessionCount === 1 ? 'session' : 'sessions'}`);
		}
		if (parts.length === 1) return parts[0];
		if (parts.length === 2) return `${parts[0]} and ${parts[1]}`;
		return `${parts[0]}, ${parts[1]}, and ${parts[2]}`;
	});

	const folderExtras = $derived.by(() => {
		const parts: string[] = [];
		if (hasSyllabus) parts.push('syllabus');
		if (hasInstructions) parts.push('instructions');
		if (hasAttachedFiles) parts.push('attached file links');
		if (parts.length === 0) return '';
		const list =
			parts.length === 1
				? parts[0]
				: parts.length === 2
					? `${parts[0]} and ${parts[1]}`
					: `${parts[0]}, ${parts[1]}, and ${parts[2]}`;
		return hasAttachedFiles
			? `Its ${list} will also be removed (files on disk are not touched).`
			: `Its ${list} will also be removed.`;
	});

	const notesSummary = $derived(
		noteCount === 0
			? ''
			: `${noteCount} imported ${noteCount === 1 ? 'note' : 'notes'} inside will move to ${parentName ? `“${parentName}”` : 'the top level'} and keep ${noteCount === 1 ? 'its' : 'their'} graph contributions.`
	);

	async function deleteWithMode() {
		const mode: DeleteMode = traces && sessionCount > 0 ? 'delete-nodes' : 'preserve-graph';
		await onconfirm(mode);
	}

	function failureText(cause: unknown): string {
		return cause instanceof ApiError ? cause.message : 'Delete failed — network error. Try again.';
	}
</script>

<ConfirmDeleteDialog
	label="Delete folder"
	testid="delete-folder-dialog"
	prefix="folder-"
	title="Delete folder?"
	names={folder.name}
	namesTestid="folder-name-code"
	retry="alert"
	{failureText}
	action={deleteWithMode}
	{onclose}
>
	{#snippet children(busy)}
		<p class="text-sm text-muted-foreground">
			{[
				`This permanently removes ${removedSummary}.`,
				folderExtras,
				notesSummary,
				sessionCount > 0
					? `Everything ${sessionCount === 1 ? 'that session' : 'those sessions'} added to the graph stays unless you check below.`
					: '',
				'This cannot be undone.'
			]
				.filter(Boolean)
				.join(' ')}
		</p>
		{#if sessionCount > 0}
			<label
				data-testid={TRACES_COPY.testid}
				class="flex cursor-pointer items-start gap-2.5 rounded-lg border px-4 py-3"
			>
				<input
					type="checkbox"
					data-testid={TRACES_COPY.checkbox}
					class="mt-0.5 size-4 shrink-0 accent-primary"
					bind:checked={traces}
					disabled={busy}
				/>
				<span class="min-w-0">
					<span class="block text-sm">
						{sessionCount === 1 ? TRACES_COPY.title : 'Also remove their graph traces'}
					</span>
					<span class="mt-1 block text-xs text-muted-foreground">{TRACES_COPY.body}</span>
				</span>
			</label>
		{/if}
	{/snippet}
</ConfirmDeleteDialog>
