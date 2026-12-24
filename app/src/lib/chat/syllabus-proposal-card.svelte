<script lang="ts">
	import { resolve } from '$app/paths';
	import { ArrowRight, CalendarDays, FolderIcon } from '@lucide/svelte';
	import {
		applySyllabusProposal,
		dismissSyllabusProposal,
		type ProposalOutcome,
		type ToolResult
	} from '#lib/api/client.js';
	import { formatShortDate, PRIORITY_META } from '#lib/syllabus/syllabus.js';
	import { cn } from '#lib/utils.js';
	import ProposalShell from './proposal-shell.svelte';
	import { ProposalDecision, type ProposalAction } from './proposal-decision.svelte.js';
	import { parseSyllabusProposal } from './syllabus-proposal.js';

	let {
		result,
		sessionId,
		saved
	}: { result: ToolResult; sessionId: string; saved?: ProposalOutcome } = $props();

	const proposal = $derived(parseSyllabusProposal(result.details));
	const decision = new ProposalDecision(() => ({ result, saved }));
	const outcome = $derived(decision.outcome);
	const statusItem = $derived(outcome?.items[0]);
	const added = $derived(new Set(proposal?.added_ids ?? []));
	const updated = $derived(new Set(proposal?.updated_ids ?? []));
	const removedIds = $derived(proposal?.removed_ids ?? []);
	const blockTitles = $derived(new Map((proposal?.blocks ?? []).map((b) => [b.id, b.title])));
	const summary = $derived(
		proposal
			? proposal.is_update
				? `Update syllabus “${proposal.title}”`
				: `Create syllabus “${proposal.title}”`
			: undefined
	);
	const statusLabels = {
		applied: 'Applied',
		stale: 'Changed since proposed',
		failed: 'Failed',
		dismissed: 'Dismissed'
	};

	function changeBadge(id: string): { label: string; cls: string } | null {
		if (!proposal?.is_update) return null;
		if (added.has(id))
			return {
				label: 'New',
				cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
			};
		if (updated.has(id))
			return {
				label: 'Updated',
				cls: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300'
			};
		return null;
	}

	function decide(action: ProposalAction) {
		const callId = result.tool_call_id;
		const folderId = proposal?.folder_id;
		void decision.decide(action, async () => {
			const reply =
				action === 'apply'
					? await applySyllabusProposal(sessionId, callId)
					: await dismissSyllabusProposal(sessionId, callId);
			if (action === 'apply' && reply.items[0]?.status === 'applied' && folderId) {
				window.dispatchEvent(new CustomEvent('verstehen:syllabus-changed', { detail: folderId }));
			}
			return reply;
		});
	}
</script>

<ProposalShell
	prefix="syllabus-proposal"
	label="Syllabus proposal"
	{summary}
	{decision}
	canApply={!!proposal}
	ondecide={decide}
>
	{#if proposal}
		<div class="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
			<span
				data-testid="syllabus-proposal-folder"
				class="inline-flex items-center gap-1 rounded-md border bg-muted/30 px-2 py-0.5"
			>
				<FolderIcon class="size-3 shrink-0" aria-hidden="true" />
				{proposal.folder_name}
			</span>
			{#if proposal.exam_date}
				<span
					data-testid="syllabus-proposal-exam-date"
					class="inline-flex items-center gap-1 rounded-md border bg-muted/30 px-2 py-0.5 tabular-nums"
				>
					<CalendarDays class="size-3 shrink-0" aria-hidden="true" />
					Exam: {formatShortDate(proposal.exam_date) ?? proposal.exam_date}
				</span>
			{/if}
			{#if proposal.teaching_style === 'problem_first'}
				<span
					data-testid="syllabus-proposal-teaching-style"
					class="inline-flex items-center gap-1 rounded-md border border-primary/40 bg-primary/10 px-2 py-0.5 font-medium text-primary"
				>
					Problem-first
				</span>
			{/if}
			<span class="px-1 tabular-nums">
				{proposal.blocks.length}
				{proposal.blocks.length === 1 ? 'block' : 'blocks'}
			</span>
		</div>
		{#if proposal.description}
			<p class="text-xs text-muted-foreground">{proposal.description}</p>
		{/if}
		<ul class="divide-y rounded-lg border bg-background/60">
			{#each proposal.blocks as block (block.id)}
				{@const badge = changeBadge(block.id)}
				{@const priority = block.priority ? PRIORITY_META[block.priority] : undefined}
				{@const deps = (block.depends_on ?? []).map((id) => blockTitles.get(id) ?? id)}
				<li data-testid="syllabus-proposal-block" class="space-y-1 px-3 py-2 text-xs">
					<div class="flex flex-wrap items-center gap-1.5">
						<span class="font-medium text-foreground">{block.title}</span>
						{#if badge}
							<span class={cn('rounded border px-1.5 py-0 text-[10px] font-medium', badge.cls)}>
								{badge.label}
							</span>
						{/if}
						{#if block.optional}
							<span
								class="rounded border border-dashed px-1.5 py-0 text-[10px] text-muted-foreground uppercase"
							>
								Optional
							</span>
						{/if}
						{#if priority}
							<span
								class={cn(
									'rounded border px-1.5 py-0 text-[10px] font-medium uppercase',
									priority.badgeClass
								)}
							>
								{priority.label}
							</span>
						{/if}
					</div>
					{#if block.sources || deps.length}
						<p class="flex flex-wrap items-center gap-x-2 text-muted-foreground">
							{#if block.sources}<span>{block.sources}</span>{/if}
							{#if deps.length}<span>After: {deps.join(', ')}</span>{/if}
						</p>
					{/if}
				</li>
			{/each}
			{#if removedIds.length > 0}
				<li class="px-3 py-2 text-xs text-destructive" data-testid="syllabus-proposal-removed">
					Removed {removedIds.length === 1 ? 'block' : 'blocks'}: {removedIds.join(', ')}
				</li>
			{/if}
		</ul>
		{#if statusItem}
			<div class="flex flex-wrap items-center justify-between gap-2 pt-1">
				<div class="space-y-0.5">
					<p
						data-testid="syllabus-proposal-outcome"
						data-status={statusItem.status}
						class="text-xs font-medium"
					>
						{statusLabels[statusItem.status]}
					</p>
					{#if statusItem.error}
						<p class="text-xs text-destructive">{statusItem.error}</p>
					{/if}
				</div>
				{#if statusItem.status === 'applied'}
					<a
						href={resolve('/(lesson)/folder/[id]/syllabus', { id: proposal.folder_id })}
						data-testid="syllabus-proposal-open"
						class="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
					>
						Open syllabus <ArrowRight class="size-3.5" aria-hidden="true" />
					</a>
				{/if}
			</div>
		{/if}
	{/if}
</ProposalShell>
