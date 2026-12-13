<script lang="ts">
	import { Quote } from '@lucide/svelte';
	import type { Reference } from '#lib/api/client.js';
	import FileIcon from '#lib/files/file-icon.svelte';
	import { previewKindFromPath } from '#lib/files/preview.js';
	import { isLessonReference } from './reference.js';

	let { reference }: { reference: Reference } = $props();
</script>

<div
	data-testid="message-reference"
	title={isLessonReference(reference) ? 'Tutor quote' : reference.path}
	class="flex max-w-full min-w-0 items-start gap-1.5 rounded-lg border bg-card px-2.5 py-1.5 text-xs"
>
	{#if isLessonReference(reference)}
		<Quote aria-hidden="true" class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
	{:else}
		<FileIcon kind={previewKindFromPath(reference.path)} />
	{/if}
	<span class="flex min-w-0 flex-col text-left">
		<span class="truncate font-medium">
			{isLessonReference(reference)
				? 'Tutor quote'
				: reference.name}{#if !isLessonReference(reference) && reference.page}<span
					class="ml-1.5 rounded-sm bg-muted px-1 text-muted-foreground"
				>
					p. {reference.page}
				</span>{/if}
		</span>
		{#if reference.quote}<span class="line-clamp-2 text-muted-foreground">
				{reference.quote}
			</span>{/if}
	</span>
</div>
