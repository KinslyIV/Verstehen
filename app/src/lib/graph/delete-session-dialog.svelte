<script lang="ts">
	import { ApiError, deleteSession, type DeleteMode, type SessionItem } from '#lib/api/client.js';
	import ConfirmDeleteDialog from './confirm-delete-dialog.svelte';
	import { TRACES_COPY } from './delete-copy.js';
	import { extractsToGraph } from './session-kinds.js';
	import { onMount } from 'svelte';
	import { getGraph } from '#lib/api/client.js';

	let {
		session,
		onclose,
		ondeleted
	}: {
		session: SessionItem;
		onclose: () => void;
		ondeleted: (id: string) => void;
	} = $props();
	let hasTraces = $state<boolean>();
	const checkingTraces = $derived(session.kind === 'chat' && hasTraces === undefined);
	const graphSource = $derived(extractsToGraph(session.kind) || hasTraces === true);
	onMount(() => {
		if (session.kind === 'chat')
			void getGraph().then(
				(graph) => {
					hasTraces =
						graph.nodes.some((n) =>
							(n.provenance ?? []).some((p) => p.session_id === session.id)
						) ||
						(graph.chains ?? []).some((c) =>
							(c.provenance ?? []).some((p) => p.session_id === session.id)
						);
				},
				() => {
					hasTraces = true;
				}
			);
	});
	let traces = $state(false);

	/** The mode follows the checkbox, so Try again is Delete pressed again. */
	async function deleteWithMode() {
		const mode: DeleteMode = traces && graphSource ? 'delete-nodes' : 'preserve-graph';
		await deleteSession(session.id, mode);
		ondeleted(session.id);
	}

	function failureText(cause: unknown): string {
		return cause instanceof ApiError ? cause.message : 'Delete failed — network error. Try again.';
	}
</script>

<ConfirmDeleteDialog
	label="Delete session"
	testid="delete-session-dialog"
	prefix=""
	title="Delete session?"
	names={session.title}
	namesTestid="session-name-code"
	retry="alert"
	blocked={checkingTraces}
	{failureText}
	action={deleteWithMode}
	{onclose}
>
	{#snippet children(busy)}
		{#if !graphSource}<p class="text-sm text-muted-foreground">
				This permanently removes the session and its background jobs. This cannot be undone.
			</p>{:else}<p class="text-sm text-muted-foreground">
				{#if session.kind === 'code'}
					This permanently removes the session, its terminals, and its extraction records. Your
					project folder and the agents' own conversation files are not touched.
				{:else if session.kind === 'chat'}
					This permanently removes the session, its messages and background jobs.
				{:else}
					This permanently removes the session — its messages, background jobs, and extraction
					records.
				{/if}
				Everything it added to the graph stays unless you check below. This cannot be undone.
			</p>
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
					<span class="block text-sm">{TRACES_COPY.title}</span>
					<span class="mt-1 block text-xs text-muted-foreground">{TRACES_COPY.body}</span>
				</span>
			</label>{/if}
	{/snippet}
</ConfirmDeleteDialog>
