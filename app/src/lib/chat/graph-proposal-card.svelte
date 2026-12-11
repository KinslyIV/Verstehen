<script lang="ts">
	import { SvelteSet } from 'svelte/reactivity';
	import {
		ApiError,
		applyGraphProposal,
		dismissGraphProposal,
		type ToolResult,
		type ProposalOutcome
	} from '#lib/api/client.js';
	import ProposalShell from './proposal-shell.svelte';
	import { parseGraphProposal, type GraphProposalItem } from './graph-proposal.js';

	let {
		result,
		sessionId,
		saved
	}: { result: ToolResult; sessionId: string; saved?: ProposalOutcome } = $props();
	const proposal = $derived(parseGraphProposal(result.details));
	const unticked = new SvelteSet<string>();
	const selected = (item: GraphProposalItem) =>
		!unticked.has(item.id) && item.dependencies.every((id) => !unticked.has(id));
	const ticked = $derived(proposal?.items.filter(selected).map((i) => i.id) ?? []);
	let pending = $state<'apply' | 'dismiss'>();
	let error = $state<string | null>(null);
	let replied = $state.raw<ProposalOutcome>();
	const outcome = $derived(
		saved ?? (replied?.tool_call_id === result.tool_call_id ? replied : undefined)
	);
	const labels = {
		applied: 'Applied',
		stale: 'Changed since proposed',
		failed: 'Failed',
		dismissed: 'Dismissed'
	};

	async function decide(action: 'apply' | 'dismiss') {
		if (pending) return;
		pending = action;
		error = null;
		try {
			replied =
				action === 'apply'
					? await applyGraphProposal(sessionId, result.tool_call_id, ticked)
					: await dismissGraphProposal(sessionId, result.tool_call_id);
		} catch (cause) {
			error =
				cause instanceof ApiError
					? cause.message
					: "Couldn't reach Verstehen. Reload to check whether this was saved, then try again.";
		} finally {
			pending = undefined;
		}
	}
</script>

<ProposalShell
	prefix="graph-proposal"
	label="Graph proposal"
	summary={proposal?.summary}
	decided={!!outcome}
	{pending}
	{error}
	canApply={!!ticked.length}
	ondecide={(action) => void decide(action)}
>
	{#if proposal}
		<ul class="divide-y rounded-lg border bg-background/60">
			{#each proposal.items as item (item.id)}
				{@const preview = item.preview}
				{@const status = outcome?.items.find((i) => i.id === item.id)}
				<li data-testid="graph-proposal-item" class="space-y-2 px-3 py-2 wrap-anywhere">
					{#if outcome}<p class="font-medium">{preview.title}</p>
					{:else}
						<label class="flex cursor-pointer items-start gap-2 font-medium">
							<input
								type="checkbox"
								class="mt-0.5 size-4 shrink-0 accent-primary"
								checked={selected(item)}
								disabled={!!pending || item.dependencies.some((id) => unticked.has(id))}
								onchange={(e) => {
									if (e.currentTarget.checked) unticked.delete(item.id);
									else unticked.add(item.id);
								}}
							/>
							<span class="min-w-0">{preview.title}</span>
						</label>
					{/if}
					<div class={outcome ? 'space-y-1' : 'space-y-1 pl-6'}>
						{#each preview.before as line, index (index)}<p class="text-muted-foreground">
								<span class="mr-1 text-xs">Before:</span>{line}
							</p>{/each}
						{#each preview.after as line, index (index)}<p>
								<span class="mr-1 text-xs text-muted-foreground">After:</span>{line}
							</p>{/each}
						{#if preview.match}<p class="text-xs text-muted-foreground">{preview.match}</p>{/if}
						{#if preview.warning}<p class="text-xs font-medium text-destructive">
								{preview.warning}
							</p>{/if}
						{#if preview.dropped_chains.length}<p class="text-xs text-destructive">
								Chains removed:
							</p>
							<ul class="list-disc pl-4 text-xs text-muted-foreground">
								{#each preview.dropped_chains as chain (chain)}<li>{chain}</li>{/each}
							</ul>{/if}
						{#if !outcome && item.dependencies.some((id) => unticked.has(id))}<p
								class="text-xs text-muted-foreground"
							>
								Select its new ideas before selecting this chain.
							</p>{/if}
						{#if status}<p
								data-testid="graph-proposal-outcome"
								data-status={status.status}
								class="text-xs font-medium"
							>
								{labels[status.status]}
							</p>
							{#if status.error}<p class="text-xs text-destructive">{status.error}</p>{/if}{/if}
					</div>
				</li>
			{/each}
		</ul>
	{/if}
</ProposalShell>
