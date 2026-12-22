<script lang="ts">
	import { ChevronRight } from '@lucide/svelte';
	import type { PDFDocumentProxy } from 'pdfjs-dist';
	import Self from './pdf-outline.svelte';
	import type { OutlineItem } from './pdf-loader.js';

	let {
		doc,
		items,
		onselectpage
	}: { doc: PDFDocumentProxy; items: OutlineItem[]; onselectpage: (page: number) => void } =
		$props();
	let collapsed = $state<Record<number, boolean>>({});

	async function select(dest: OutlineItem['dest']) {
		const explicit = typeof dest === 'string' ? await doc.getDestination(dest) : dest;
		const target = explicit?.[0];
		if (target === null || target === undefined) return;
		const index = typeof target === 'object' ? await doc.getPageIndex(target as never) : target;
		onselectpage(Number(index) + 1);
	}
</script>

<ul class="text-[13px]">
	{#each items as item, index (index)}
		<li>
			<div class="flex items-start gap-0.5">
				{#if item.items.length}
					<button
						type="button"
						class="grid size-7 shrink-0 place-items-center rounded-md hover:bg-accent"
						aria-label={collapsed[index] ? 'Expand' : 'Collapse'}
						aria-expanded={!collapsed[index]}
						onclick={() => (collapsed[index] = !collapsed[index])}
					>
						<ChevronRight
							class="size-3 transition-transform {collapsed[index] ? '' : 'rotate-90'}"
							aria-hidden="true"
						/>
					</button>
				{:else}
					<span class="w-1 shrink-0"></span>
				{/if}
				<button
					type="button"
					class="min-h-8 min-w-0 flex-1 rounded-md px-2 py-1 text-left wrap-anywhere hover:bg-accent coarse:min-h-11"
					onclick={() => void select(item.dest)}
				>
					{item.title}
				</button>
			</div>
			{#if item.items.length && !collapsed[index]}
				<div class="ml-3"><Self {doc} items={item.items} {onselectpage} /></div>
			{/if}
		</li>
	{/each}
</ul>
