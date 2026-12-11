<script lang="ts">
	import { resolve } from '$app/paths';
	import { Check, ChevronRight, LoaderCircle } from '@lucide/svelte';
	import type { Station, StationIdea } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import ToolContent from '#lib/questions/tool-content.svelte';
	import { cn } from '#lib/utils.js';
	import { practiceLabel, statusLabel } from './stations.js';

	type Props = {
		/** A station, or the ideas no station took: they have no number, status, or buttons. */
		station: Station | { title: string; ideas: StationIdea[] };
		number?: number;
		launching?: boolean;
		disabled?: boolean;
		failure?: string;
		onpractice?: () => void;
	};
	let {
		station,
		number,
		launching = false,
		disabled = false,
		failure,
		onpractice
	}: Props = $props();

	let open = $state(false);
	const planned = $derived('status' in station ? station : undefined);
	const ideaCount = $derived(
		`${station.ideas.length} ${station.ideas.length === 1 ? 'idea' : 'ideas'}`
	);
</script>

<li
	data-testid="station-card"
	data-status={planned?.status ?? 'not-placed'}
	class="rounded-xl border bg-card text-card-foreground"
>
	<div class="flex items-center gap-2 p-2 pr-3">
		<button
			type="button"
			aria-expanded={open}
			class="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-accent/50"
			onclick={() => (open = !open)}
		>
			<ChevronRight
				class={cn(
					'size-3.5 shrink-0 text-muted-foreground transition-transform',
					open && 'rotate-90'
				)}
				aria-hidden="true"
			/>
			{#if planned}
				<span
					class={cn(
						'flex size-6 shrink-0 items-center justify-center rounded-full border text-xs',
						planned.status === 'completed'
							? 'border-primary bg-primary text-primary-foreground'
							: 'text-muted-foreground'
					)}
					aria-hidden="true"
				>
					{#if planned.status === 'completed'}<Check class="size-3.5" />{:else}{number}{/if}
				</span>
			{/if}
			<span class="min-w-0 flex-1">
				<span class="block truncate text-sm font-medium">{station.title}</span>
				<span class="block text-xs text-muted-foreground">
					{#if planned}<span data-testid="station-status">{statusLabel(planned)}</span><span
							aria-hidden="true"
							class="px-1"
						>
							·
						</span>{/if}{ideaCount}
				</span>
			</span>
		</button>
		{#if planned && planned.ideas.length > 0}
			{#if planned.resume_session_id}
				<Button
					href={resolve('/(lesson)/session/[id]', { id: planned.resume_session_id })}
					variant="outline"
					size="sm"
					data-testid="station-resume"
				>
					Resume
				</Button>
			{/if}
			<Button
				size="sm"
				variant={planned.resume_session_id ? 'ghost' : 'default'}
				data-testid="station-practice"
				disabled={disabled || launching}
				onclick={onpractice}
			>
				{#if launching}
					<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Starting…
				{:else}
					{practiceLabel(planned)}
				{/if}
			</Button>
		{/if}
	</div>
	{#if failure}
		<p role="alert" class="px-4 pb-3 text-xs text-destructive">{failure}</p>
	{/if}
	{#if open}
		<div class="space-y-3 border-t px-4 py-3" data-testid="station-details">
			{#if planned?.summary}
				<ToolContent
					content={planned.summary}
					class="text-xs leading-relaxed text-muted-foreground"
				/>
			{/if}
			{#if station.ideas.length === 0}
				<p class="text-xs text-muted-foreground">No ideas yet.</p>
			{:else}
				<ul class="space-y-2.5">
					{#each station.ideas as idea (idea.id)}
						<li class="flex items-start gap-3" data-testid="station-idea">
							<div class="min-w-0 flex-1">
								<ToolContent content={idea.name} class="text-sm leading-snug font-medium" />
								<ToolContent
									content={idea.statement}
									class="mt-0.5 text-xs leading-relaxed text-muted-foreground"
								/>
							</div>
							{#if idea.solved > 0}
								<span class="shrink-0 text-xs text-muted-foreground" data-testid="idea-solved">
									{idea.solved}×
								</span>
							{/if}
						</li>
					{/each}
				</ul>
			{/if}
		</div>
	{/if}
</li>
