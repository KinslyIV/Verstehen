<script lang="ts">
	import type { Reference } from '#lib/api/client.js';
	import ReferenceCard from '#lib/references/reference-card.svelte';

	let { text, references = [] }: { text: string; references?: Reference[] } = $props();
</script>

<div
	data-testid="thinking-card"
	class="border-l-2 border-muted-foreground/30 bg-card/50 py-1 pl-3 text-sm"
>
	<div class="text-xs font-medium tracking-wide text-muted-foreground uppercase">Your thinking</div>
	{#if references.length}<div class="mt-1 flex flex-col items-start gap-1">
			{#each references as reference, index (index)}<ReferenceCard {reference} />{/each}
		</div>{/if}
	<p class="mt-1 whitespace-pre-wrap text-foreground/80">{text}</p>
</div>
