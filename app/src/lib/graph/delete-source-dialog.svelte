<script lang="ts">
	import type { SourceEntry, SourceFolder } from '#lib/api/client.js';
	import ConfirmDeleteDialog from './confirm-delete-dialog.svelte';
	import { nameList } from './delete-copy.js';

	let {
		sources,
		folders,
		ondelete,
		onclose
	}: {
		sources: SourceEntry[];
		folders: SourceFolder[];
		ondelete: (deleteSessions: boolean) => Promise<void>;
		onclose: () => void;
	} = $props();
	let deleteSessions = $state(false);
	const chats = $derived(sources.filter((source) => source.kind === 'chat'));
	const names = $derived([
		...sources.map((source) => source.label ?? source.id),
		...folders.map((folder) => folder.name)
	]);
</script>

<ConfirmDeleteDialog
	label="Delete sources"
	testid="delete-source-dialog"
	prefix="source-"
	title="Delete selected sources and folders?"
	names={nameList(names)}
	namesTestid="source-deletion-names"
	retry="confirm"
	action={async () => {
		await ondelete(deleteSessions);
		onclose();
	}}
	{onclose}
>
	{#snippet children(busy)}
		{#if sources.length > 0}
			<p class="text-sm text-muted-foreground" data-testid="source-deletion-contributions">
				Removes these sources’ contributions to propositions and reasoning chains. Knowledge
				supported by other sources survives; knowledge supported only by these sources is removed.
			</p>
		{/if}
		<p class="-mt-3 text-xs text-muted-foreground">
			Imported source records are removed, but original files on disk are never changed. Selected
			folders are removed only when empty; folders needed by kept sessions remain.
		</p>
		{#if chats.length > 0}
			<label class="flex cursor-pointer items-start gap-2.5 rounded-lg border px-4 py-3">
				<input
					type="checkbox"
					data-testid="delete-source-sessions"
					class="mt-0.5 size-4 shrink-0 accent-primary"
					bind:checked={deleteSessions}
					disabled={busy}
				/>
				<span class="min-w-0">
					<span class="block text-sm">
						Also delete the {chats.length} selected {chats.length === 1 ? 'session' : 'sessions'}
					</span>
					<span class="mt-1 block text-xs text-muted-foreground">
						Unchecked, conversations stay in their current folders and can be extracted again.
						Either way, their graph contributions and extraction coverage are cleared. Checking this
						also permanently deletes their messages and background jobs.
					</span>
				</span>
			</label>
		{/if}
	{/snippet}
</ConfirmDeleteDialog>
