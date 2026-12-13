<script lang="ts">
	import { Quote, X } from '@lucide/svelte';
	import type { Reference } from '#lib/api/client.js';
	import FileIcon from '#lib/files/file-icon.svelte';
	import { previewKindFromPath } from '#lib/files/preview.js';
	import { isLessonReference } from './reference.js';

	let {
		references,
		testid,
		onremove
	}: {
		references: Reference[];
		testid: string;
		onremove: (index: number) => void;
	} = $props();
</script>

{#if references.length}
	<ul
		data-testid={testid}
		aria-label="Quoted passages"
		class="flex w-full flex-wrap gap-1.5 px-1 pt-1"
	>
		{#each references as reference, index (index)}
			{@const title = isLessonReference(reference) ? 'Tutor quote' : reference.name}
			<li
				title={isLessonReference(reference) ? 'Tutor quote' : reference.path}
				class="flex max-w-full min-w-0 items-start gap-1.5 rounded-md border bg-muted/40 py-1 pr-1 pl-2 text-xs"
			>
				{#if isLessonReference(reference)}
					<Quote aria-hidden="true" class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
				{:else}
					<FileIcon kind={previewKindFromPath(reference.path)} />
				{/if}
				<span class="flex min-w-0 flex-col">
					<span class="truncate font-medium">
						{title}{#if !isLessonReference(reference) && reference.page}<span
								class="text-muted-foreground"
							>
								· p. {reference.page}
							</span>{/if}
					</span>
					{#if reference.quote}<span class="line-clamp-1 text-muted-foreground">
							{reference.quote}
						</span>{/if}
				</span>
				<button
					type="button"
					aria-label="Remove reference {title}"
					class="rounded-sm p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
					onclick={() => onremove(index)}
				>
					<X class="size-3" aria-hidden="true" />
				</button>
			</li>
		{/each}
	</ul>
{/if}
