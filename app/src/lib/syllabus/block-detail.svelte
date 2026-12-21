<script lang="ts">
	import { resolve } from '$app/paths';
	import {
		BookOpen,
		ChevronDown,
		Dumbbell,
		Link2,
		LoaderCircle,
		Pencil,
		Plus,
		Sparkles,
		Trash2,
		Unlink,
		Waypoints
	} from '@lucide/svelte';
	import type { BlockCoverage, SyllabusBlockView } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import { BlockSplitter } from '#lib/markdown/blocks.js';
	import MarkdownBlock from '#lib/markdown/markdown-block.svelte';
	import { transformSettledMathDelimiters } from '#lib/markdown/math-delims.js';
	import { cn } from '#lib/utils.js';
	import 'katex/dist/katex.min.css';
	import '#lib/markdown/markdown.css';
	import {
		BLOCK_STATUSES,
		COVERAGE_META,
		findObjectiveCoverage,
		formatShortDate,
		PRIORITY_META,
		STATUS_META,
		type BlockStatus
	} from './syllabus.js';

	let {
		block,
		blockCoverage,
		launching,
		busy,
		onstatus,
		onedit,
		ondelete,
		onlaunch,
		onunlinksession,
		onunlinkconcept,
		onopenconceptpicker,
		onopensessionpicker
	}: {
		block: SyllabusBlockView;
		blockCoverage?: BlockCoverage;
		launching?: string;
		busy: boolean;
		onstatus: (status: BlockStatus) => Promise<boolean>;
		onedit: () => void;
		ondelete: () => void;
		onlaunch: (kind: 'teach' | 'practice', objective?: string) => void;
		onunlinksession: (sessionId: string) => Promise<boolean>;
		onunlinkconcept: (conceptId: string) => Promise<boolean>;
		onopenconceptpicker: () => void;
		onopensessionpicker: () => void;
	} = $props();

	let confirmingDelete = $state(false);
	const splitter = new BlockSplitter();
	const noteBlocks = $derived(
		block.notes?.trim() ? splitter.split(transformSettledMathDelimiters(block.notes), false) : []
	);
	const targetDate = $derived(formatShortDate(block.target_date));
	const priority = $derived(block.priority ? PRIORITY_META[block.priority] : undefined);
	const currentStatus = $derived(STATUS_META[block.status]);
	const launchKey = (kind: 'teach' | 'practice', objective?: string) =>
		`${block.id}:${kind}:${objective ?? ''}`;
</script>

<div class="flex flex-col gap-5 p-4 md:p-5" data-testid="syllabus-block-detail">
	<div class="space-y-2.5">
		<div class="flex items-start justify-between gap-2">
			<div class="min-w-0 space-y-1">
				<h2
					class="text-base font-semibold tracking-tight break-words"
					data-testid="block-detail-title"
				>
					{block.title}
				</h2>
				{#if block.sources}
					<p class="text-xs leading-relaxed text-muted-foreground">{block.sources}</p>
				{/if}
			</div>
			<div class="flex shrink-0 items-center gap-1">
				<Button
					variant="ghost"
					size="icon-sm"
					aria-label="Edit block"
					data-testid="block-edit-button"
					onclick={onedit}
				>
					<Pencil class="size-3.5" />
				</Button>
				{#if confirmingDelete}
					<Button
						variant="destructive"
						size="xs"
						data-testid="block-delete-confirm"
						onclick={() => {
							confirmingDelete = false;
							ondelete();
						}}
					>
						Delete
					</Button>
					<Button variant="ghost" size="xs" onclick={() => (confirmingDelete = false)}>
						Cancel
					</Button>
				{:else}
					<Button
						variant="ghost"
						size="icon-sm"
						aria-label="Delete block"
						data-testid="block-delete-button"
						onclick={() => (confirmingDelete = true)}
					>
						<Trash2 class="size-3.5 text-muted-foreground hover:text-destructive" />
					</Button>
				{/if}
			</div>
		</div>

		<div class="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
			<DropdownMenu.Root>
				<DropdownMenu.Trigger>
					{#snippet child({ props })}
						<button
							{...props}
							type="button"
							data-testid="block-status-trigger"
							data-status={block.status}
							aria-label="Block status: {currentStatus.label}"
							class={cn(
								'inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium transition-colors',
								currentStatus.badgeClass
							)}
						>
							<span aria-hidden="true">{currentStatus.glyph}</span>
							{currentStatus.label}
							<ChevronDown class="size-3 opacity-70" aria-hidden="true" />
						</button>
					{/snippet}
				</DropdownMenu.Trigger>
				<DropdownMenu.Content align="start">
					{#each BLOCK_STATUSES as status (status)}
						{@const meta = STATUS_META[status]}
						<DropdownMenu.Item
							data-testid="block-status-{status}"
							onclick={() => void onstatus(status)}
						>
							<span class="w-3.5 text-center text-muted-foreground" aria-hidden="true">
								{meta.glyph}
							</span>
							<span class="flex-1">{meta.label}</span>
							{#if block.status === status}
								<span class="text-[10px] text-muted-foreground">Current</span>
							{/if}
						</DropdownMenu.Item>
					{/each}
				</DropdownMenu.Content>
			</DropdownMenu.Root>
			{#if block.optional}
				<span class="rounded border border-dashed px-1.5 py-0.5 text-[10px] font-medium uppercase">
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
			{#if targetDate}
				<span class="tabular-nums">Target: {targetDate}</span>
			{/if}
		</div>

		<div class="flex flex-wrap gap-2 pt-1">
			<Button
				size="sm"
				disabled={busy}
				data-testid="block-start-lesson"
				onclick={() => onlaunch('teach')}
			>
				{#if launching === launchKey('teach')}
					<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
				{:else}
					<BookOpen class="size-3.5" aria-hidden="true" />
				{/if}
				Start Lesson
			</Button>
			<Button
				variant="outline"
				size="sm"
				disabled={busy}
				data-testid="block-start-practice"
				onclick={() => onlaunch('practice')}
			>
				{#if launching === launchKey('practice')}
					<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
				{:else}
					<Dumbbell class="size-3.5" aria-hidden="true" />
				{/if}
				Start Practice
			</Button>
		</div>
	</div>

	{#if blockCoverage}
		<section
			class="space-y-1.5 rounded-lg border bg-card p-3"
			aria-label="Coverage summary"
			data-testid="block-coverage-summary"
		>
			<div class="flex items-center gap-2">
				<span class="text-xs font-medium text-muted-foreground uppercase">Coverage</span>
				<span
					class={cn(
						'rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase',
						COVERAGE_META[blockCoverage.status].badgeClass
					)}
				>
					{COVERAGE_META[blockCoverage.status].label}
				</span>
			</div>
			{#if blockCoverage.reason}
				<p class="text-xs text-muted-foreground">{blockCoverage.reason}</p>
			{/if}
		</section>
	{/if}

	{#if (block.objectives ?? []).length > 0}
		<section class="space-y-2" aria-label="Learning objectives">
			<h3 class="text-xs font-medium tracking-wide text-muted-foreground uppercase">Objectives</h3>
			<ul class="space-y-2">
				{#each block.objectives ?? [] as objective (objective)}
					{@const objCov = findObjectiveCoverage(blockCoverage, objective)}
					<li class="flex items-start gap-2 text-xs leading-relaxed" data-testid="block-objective">
						<span
							aria-hidden="true"
							class="mt-1.5 size-1.5 shrink-0 rounded-full bg-muted-foreground/50"
						></span>
						<div class="min-w-0 flex-1 space-y-1">
							<div class="flex items-start justify-between gap-2">
								<span class="min-w-0 flex-1 text-foreground">{objective}</span>
								{#if objCov}
									<span
										class={cn(
											'shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase',
											COVERAGE_META[objCov.status].badgeClass
										)}
									>
										{COVERAGE_META[objCov.status].label}
									</span>
								{/if}
							</div>
							{#if objCov?.reason}
								<p class="text-muted-foreground">{objCov.reason}</p>
							{/if}
							{#if objCov && (objCov.status === 'partial' || objCov.status === 'missing')}
								<Button
									variant="outline"
									size="xs"
									disabled={busy}
									data-testid="objective-learn-this"
									onclick={() => onlaunch('teach', objective)}
								>
									{#if launching === launchKey('teach', objective)}
										<LoaderCircle class="size-3 animate-spin" aria-hidden="true" />
									{:else}
										<Sparkles class="size-3" aria-hidden="true" />
									{/if}
									Learn this
								</Button>
							{/if}
						</div>
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	{#if noteBlocks.length > 0}
		<section class="space-y-1.5" aria-label="Notes">
			<h3 class="text-xs font-medium tracking-wide text-muted-foreground uppercase">Notes</h3>
			<div
				class="markdown border-l-2 border-border pl-3 text-xs leading-relaxed text-foreground/90"
			>
				{#each noteBlocks as source, index (index)}
					<MarkdownBlock {source} mathTransformed streaming={false} />
				{/each}
			</div>
		</section>
	{/if}

	<section class="space-y-2" aria-label="Linked sessions">
		<div class="flex items-center justify-between gap-2">
			<h3 class="text-xs font-medium tracking-wide text-muted-foreground uppercase">
				Sessions ({(block.resolved_sessions ?? []).length})
			</h3>
			<Button
				variant="ghost"
				size="xs"
				data-testid="block-link-session"
				onclick={onopensessionpicker}
			>
				<Link2 class="size-3" aria-hidden="true" /> Link session…
			</Button>
		</div>
		{#if (block.resolved_sessions ?? []).length === 0}
			<p class="text-xs text-muted-foreground">No sessions linked yet.</p>
		{:else}
			<ul class="space-y-1">
				{#each block.resolved_sessions ?? [] as session (session.id)}
					<li class="flex items-center gap-1 rounded-md border bg-card/60 px-2.5 py-1.5 text-xs">
						<a
							href={resolve('/(lesson)/session/[id]', { id: session.id })}
							class="min-w-0 flex-1 truncate font-medium hover:underline"
							data-testid="block-session-link-{session.id}"
						>
							{session.title}
						</a>
						<span class="shrink-0 text-[10px] text-muted-foreground capitalize">
							{session.kind}
						</span>
						<Button
							variant="ghost"
							size="icon-sm"
							class="size-6 shrink-0"
							aria-label="Unlink {session.title}"
							data-testid="block-unlink-session-{session.id}"
							onclick={() => void onunlinksession(session.id)}
						>
							<Unlink class="size-3" />
						</Button>
					</li>
				{/each}
			</ul>
		{/if}
	</section>

	<section class="space-y-2" aria-label="Knowledge concepts">
		<div class="flex items-center justify-between gap-2">
			<h3 class="text-xs font-medium tracking-wide text-muted-foreground uppercase">
				Knowledge concepts ({(block.resolved_concepts ?? []).length})
			</h3>
			<Button
				variant="ghost"
				size="xs"
				data-testid="block-link-concept"
				onclick={onopenconceptpicker}
			>
				<Plus class="size-3" aria-hidden="true" /> Link concept…
			</Button>
		</div>
		{#if (block.resolved_concepts ?? []).length === 0}
			<p class="text-xs text-muted-foreground">
				No concepts linked yet. Concepts extracted from linked sessions appear here automatically.
			</p>
		{:else}
			<ul class="space-y-1">
				{#each block.resolved_concepts ?? [] as concept (concept.id)}
					<li
						class="flex items-start gap-2 rounded-md border bg-card/60 px-2.5 py-1.5 text-xs"
						data-testid="block-concept-item-{concept.id}"
					>
						<Waypoints class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
						<div class="min-w-0 flex-1">
							<div class="flex flex-wrap items-center gap-1.5">
								<a
									href={resolve('/(lesson)/graph')}
									class="font-medium text-foreground hover:underline"
								>
									{concept.name}
								</a>
								<span
									class="rounded border px-1 py-0 text-[10px] text-muted-foreground"
									data-testid="block-concept-source-{concept.id}"
								>
									{concept.source === 'manual' ? 'Manual' : 'From session'}
								</span>
							</div>
							{#if concept.statement}
								<p class="line-clamp-2 text-muted-foreground">{concept.statement}</p>
							{/if}
						</div>
						{#if concept.source === 'manual'}
							<Button
								variant="ghost"
								size="icon-sm"
								class="size-6 shrink-0"
								aria-label="Unlink {concept.name}"
								data-testid="block-unlink-concept-{concept.id}"
								onclick={() => void onunlinkconcept(concept.id)}
							>
								<Unlink class="size-3" />
							</Button>
						{/if}
					</li>
				{/each}
			</ul>
		{/if}
	</section>
</div>
