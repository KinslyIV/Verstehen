<script lang="ts">
	import { ChevronRight } from '@lucide/svelte';
	import { collapseUnchanged, lineDiff, type DiffLine } from './line-diff.js';
	import type { Preview } from './settings-proposal.js';

	let { preview }: { preview: Extract<Preview, { kind: 'folder_instructions' }> } = $props();

	let open = $state(false);
	const lines = $derived.by((): DiffLine[] => {
		if (preview.current === null && preview.proposed !== null)
			return preview.proposed.split('\n').map((text) => ({ kind: 'added', text }));
		if (preview.current !== null && preview.proposed === null)
			return preview.current.split('\n').map((text) => ({ kind: 'removed', text }));
		return lineDiff(preview.current ?? '', preview.proposed ?? '');
	});
	const rows = $derived(open ? collapseUnchanged(lines) : []);
	const added = $derived(lines.filter((line) => line.kind === 'added').length);
	const removed = $derived(lines.filter((line) => line.kind === 'removed').length);
	const marks = { same: ' ', added: '+', removed: '-' } as const;
	const tones = {
		same: 'text-muted-foreground',
		added: 'bg-emerald-500/15',
		removed: 'bg-destructive/15'
	} as const;
</script>

<details class="group mt-1" bind:open>
	<summary
		class="flex cursor-pointer list-none items-center gap-1 text-xs font-medium [&::-webkit-details-marker]:hidden"
	>
		<ChevronRight class="size-3 shrink-0 group-open:rotate-90" aria-hidden="true" />
		Changes to folder instructions (+{added} −{removed} lines)
	</summary>
	{#if open}
		<div
			data-testid="settings-proposal-diff"
			class="mt-1 max-h-96 overflow-y-auto rounded-md border py-1 font-mono text-xs"
		>
			{#each rows as row, index (index)}
				{#if row.kind === 'gap'}
					<div class="px-2 py-0.5 text-center text-muted-foreground/70">
						{row.count} unchanged {row.count === 1 ? 'line' : 'lines'}
					</div>
				{:else}
					<div data-diff={row.kind} class="flex gap-2 px-2 {tones[row.kind]}">
						<span class="shrink-0 select-none" aria-hidden="true">{marks[row.kind]}</span>
						{#if row.kind !== 'same'}<span class="sr-only">{row.kind}:</span>{/if}
						<span class="min-w-0 wrap-anywhere whitespace-pre-wrap">{row.text}</span>
					</div>
				{/if}
			{/each}
		</div>
	{/if}
</details>
