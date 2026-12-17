<script lang="ts">
	import type { Reference, UserImage } from '#lib/api/client.js';
	import ReferenceCard from '#lib/references/reference-card.svelte';
	import MessageImages from '#lib/session/message-images.svelte';
	import LearnerMarkdown from '#lib/markdown/learner-markdown.svelte';

	let {
		text,
		references = [],
		images = []
	}: { text: string; references?: Reference[]; images?: UserImage[] } = $props();
</script>

<div
	data-testid="thinking-card"
	class="border-l-2 border-muted-foreground/30 bg-card/50 py-1 pl-3 text-sm"
>
	<div class="text-xs font-medium tracking-wide text-muted-foreground uppercase">Your thinking</div>
	{#if references.length}<div class="mt-1 flex flex-col items-start gap-1">
			{#each references as reference, index (index)}<ReferenceCard {reference} />{/each}
		</div>{/if}
	{#if images.length}<div class="mt-1"><MessageImages {images} align="start" /></div>{/if}
	{#if text}<LearnerMarkdown content={text} class="mt-1 text-foreground/80" />{/if}
</div>
