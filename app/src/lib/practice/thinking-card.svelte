<script lang="ts">
	import type { Reference, UserImage } from '#lib/api/client.js';
	import ReferenceCard from '#lib/references/reference-card.svelte';
	import MessageImages from '#lib/session/message-images.svelte';
	import LearnerMarkdown from '#lib/markdown/learner-markdown.svelte';
	import { PRACTICE_ACTION_LABELS, type ExplicitPracticeAction } from './state.js';

	let {
		text,
		references = [],
		images = [],
		action
	}: {
		text: string;
		references?: Reference[];
		images?: UserImage[];
		action?: ExplicitPracticeAction;
	} = $props();
</script>

<div
	data-testid="thinking-card"
	data-action={action}
	class="border-l-2 border-muted-foreground/30 bg-card/50 py-1 pl-3 text-sm"
>
	<div class="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
		{#if action}
			<span
				data-testid="thinking-action-label"
				class="rounded-md border bg-muted/40 px-1.5 py-0.5 text-[11px] font-medium text-foreground/80"
			>
				{PRACTICE_ACTION_LABELS[action]}
			</span>
		{:else}
			Your thinking
		{/if}
	</div>
	{#if references.length}<div class="mt-1 flex flex-col items-start gap-1">
			{#each references as reference, index (index)}<ReferenceCard {reference} />{/each}
		</div>{/if}
	{#if images.length}<div class="mt-1"><MessageImages {images} align="start" /></div>{/if}
	{#if text}<LearnerMarkdown content={text} class="mt-1 text-foreground/80" />{/if}
</div>
