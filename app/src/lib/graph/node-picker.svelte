<script lang="ts">
	import { Waypoints } from '@lucide/svelte';
	import { pickChipLabel } from './picks.js';

	let { count, onopen, onclear }: { count: number; onopen: () => void; onclear: () => void } =
		$props();
</script>

<div class="flex max-w-full flex-wrap items-center justify-end gap-1.5">
	<button
		type="button"
		title="Choose concepts from your knowledge graph"
		data-testid="node-picker-chip"
		class="flex min-h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[13px] transition-colors coarse:min-h-11 {count >
		0
			? 'bg-card text-foreground hover:bg-accent'
			: 'border-transparent bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground'}"
		onclick={onopen}
	>
		<Waypoints aria-hidden="true" class="size-3.5 text-muted-foreground" />
		{pickChipLabel(count)}
	</button>
	{#if count > 0}
		<button
			type="button"
			data-testid="node-picker-clear"
			class="min-h-8 cursor-pointer rounded-md px-2 py-1 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground coarse:min-h-11"
			onclick={onclear}
		>
			Clear
		</button>
	{/if}
</div>
