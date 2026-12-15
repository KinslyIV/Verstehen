<script lang="ts">
	import { resolve } from '$app/paths';
	import { ChevronRight } from '@lucide/svelte';
	import type { PracticeAttempt, StationIdea } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import ToolContent from '#lib/questions/tool-content.svelte';
	import { formatMessageTime } from '#lib/session/message-meta.js';
	import { cn } from '#lib/utils.js';
	import { MODE_LABELS, OUTCOME_LABELS, attemptHelp, problemQuery } from './stations.js';

	/** One idea of a station: its practice counts, and on demand every attempt linking to its problem. */
	let { idea, attempts }: { idea: StationIdea; attempts: PracticeAttempt[] } = $props();

	let open = $state(false);
	const last = $derived(formatMessageTime(idea.last_practiced ?? undefined)?.short);
	const modes = $derived(
		(Object.keys(MODE_LABELS) as (keyof typeof MODE_LABELS)[]).map((mode) => ({
			label: MODE_LABELS[mode],
			count: idea.modes[mode]
		}))
	);
</script>

<li data-testid="station-idea">
	<div class="flex items-start gap-3">
		<div class="min-w-0 flex-1">
			<ToolContent content={idea.name} class="text-sm leading-snug font-medium" />
			<ToolContent
				content={idea.statement}
				class="mt-0.5 text-xs leading-relaxed text-muted-foreground"
			/>
		</div>
		<span class="shrink-0 text-xs text-muted-foreground" data-testid="idea-solved">
			{idea.solved}×
		</span>
	</div>
	{#if last}
		<div
			class="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground"
			data-testid="idea-practice"
		>
			{#each modes as mode (mode.label)}
				<span>{mode.label} <span class="text-foreground tabular-nums">{mode.count}</span></span>
			{/each}
			<span aria-hidden="true">·</span>
			<span>Independent <span class="text-foreground tabular-nums">{idea.independent}</span></span>
			<span>With hints <span class="text-foreground tabular-nums">{idea.with_hints}</span></span>
			<span aria-hidden="true">·</span>
			<span>Last {last}</span>
			<button
				type="button"
				aria-expanded={open}
				data-testid="idea-history-toggle"
				class="flex items-center gap-0.5 rounded px-1 text-foreground hover:bg-accent/50"
				onclick={() => (open = !open)}
			>
				<ChevronRight
					class={cn('size-3 transition-transform', open && 'rotate-90')}
					aria-hidden="true"
				/>
				History ({attempts.length})
			</button>
		</div>
		{#if open}
			<ol class="mt-2 divide-y rounded-lg border" data-testid="idea-history">
				{#each attempts as attempt (`${attempt.session_id}/${attempt.problem_entry_id}`)}
					<li>
						<Button
							href={`${resolve('/(lesson)/session/[id]', { id: attempt.session_id })}${problemQuery(attempt)}`}
							variant="ghost"
							data-testid="idea-attempt"
							class="grid h-auto w-full grid-cols-[auto_1fr] items-baseline justify-start gap-x-3 gap-y-0.5 rounded-none px-3 py-2 text-left text-xs font-normal whitespace-normal hover:bg-accent/50 sm:grid-cols-[7rem_7rem_1fr]"
						>
							<span class="text-muted-foreground tabular-nums">
								{formatMessageTime(attempt.concluded_at)?.short}
							</span>
							<span>{attempt.mode ? MODE_LABELS[attempt.mode] : 'Problem'}</span>
							<span class="col-span-2 text-muted-foreground sm:col-span-1">
								<span class="text-foreground">{OUTCOME_LABELS[attempt.outcome]}</span>
								· {attemptHelp(attempt)}
							</span>
						</Button>
					</li>
				{/each}
			</ol>
		{/if}
	{:else}
		<p class="mt-1.5 text-xs text-muted-foreground">Not practised yet.</p>
	{/if}
</li>
