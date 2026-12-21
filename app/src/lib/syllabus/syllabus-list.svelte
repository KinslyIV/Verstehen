<script lang="ts">
	import type { BlockCoverage, SyllabusBlockView } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';
	import {
		COVERAGE_META,
		formatShortDate,
		PRIORITY_META,
		STATUS_META,
		topologicalOrder
	} from './syllabus.js';

	let {
		blocks,
		selectedId,
		coverageByBlock,
		onselect
	}: {
		blocks: readonly SyllabusBlockView[];
		selectedId?: string;
		coverageByBlock?: Map<string, BlockCoverage>;
		onselect: (blockId: string) => void;
	} = $props();

	const ordered = $derived(topologicalOrder(blocks));
</script>

<ul class="flex flex-col gap-1.5 p-4" aria-label="Syllabus blocks" data-testid="syllabus-list">
	{#each ordered as block (block.id)}
		{@const status = STATUS_META[block.status]}
		{@const priority = block.priority ? PRIORITY_META[block.priority] : undefined}
		{@const coverage = coverageByBlock?.get(block.id)}
		{@const targetDate = formatShortDate(block.target_date)}
		<li>
			<button
				type="button"
				data-testid="syllabus-list-item-{block.id}"
				aria-pressed={selectedId === block.id}
				class={cn(
					'flex w-full flex-col gap-1 rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/50 coarse:min-h-11',
					block.optional && 'border-dashed',
					selectedId === block.id ? 'border-primary bg-accent/60' : 'border-border bg-card'
				)}
				onclick={() => onselect(block.id)}
			>
				<div class="flex items-start gap-2">
					<span
						aria-label={status.label}
						class={cn(
							'mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full border text-xs',
							status.badgeClass
						)}
					>
						{status.glyph}
					</span>
					<div class="min-w-0 flex-1">
						<div class="flex flex-wrap items-center gap-1.5">
							<span class="text-sm font-medium text-foreground">{block.title}</span>
							{#if block.optional}
								<span
									class="rounded border border-dashed px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground uppercase"
								>
									Optional
								</span>
							{/if}
							{#if priority}
								<span
									class={cn(
										'rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase',
										priority.badgeClass
									)}
								>
									{priority.label}
								</span>
							{/if}
							{#if coverage}
								<span
									class={cn(
										'rounded border px-1.5 py-0.5 text-[10px] font-medium',
										COVERAGE_META[coverage.status].badgeClass
									)}
								>
									{COVERAGE_META[coverage.status].label}
								</span>
							{/if}
						</div>
						{#if block.sources || targetDate}
							<p class="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
								{#if block.sources}<span>{block.sources}</span>{/if}
								{#if targetDate}<span class="tabular-nums">Target: {targetDate}</span>{/if}
							</p>
						{/if}
					</div>
				</div>
			</button>
		</li>
	{/each}
</ul>
