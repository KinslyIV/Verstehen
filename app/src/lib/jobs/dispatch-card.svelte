<script lang="ts">
	import { Check, LoaderCircle, X } from '@lucide/svelte';
	import type { JobRecord } from '#lib/api/client.js';
	import { dispatchFailure, dispatchLabel, elapsedSeconds, type JobKind } from './jobs.js';

	let { kind, job, now }: { kind: JobKind; job?: JobRecord; now: number } = $props();
	const label = $derived(dispatchLabel[kind]);
	const failure = $derived(dispatchFailure(job));
	const account = $derived(job?.usage?.account_kind);
	const provider = $derived(
		account === 'claude_code' ? 'Claude Code' : account === 'chatgpt' ? 'ChatGPT' : account
	);
</script>

{#if !job || job.status === 'running'}
	<div class="rounded-xl border bg-card p-4 text-card-foreground" data-testid="dispatch-card">
		<div
			class="flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase"
		>
			<LoaderCircle class="size-3 animate-spin" aria-label={`${label} running`} />
			{label}
			{#if job}<span class="font-normal">· {elapsedSeconds(job, now)}s</span>{/if}
		</div>
		{#if job?.activity}<p
				class="mt-1 truncate text-sm text-muted-foreground"
				data-testid="dispatch-activity-line"
			>
				{job.activity}
			</p>{/if}
		{#if !job}<p class="mt-1 text-sm text-muted-foreground" data-testid="dispatch-pending">
				Dispatched…
			</p>{/if}
	</div>
{:else if failure}
	<details class="group w-full text-xs text-muted-foreground" data-testid="dispatch-settled">
		<summary
			class="flex cursor-pointer list-none flex-wrap items-center gap-2 select-none [&::-webkit-details-marker]:hidden"
		>
			<X class="size-3.5 text-destructive" />
			<span class="font-medium tracking-wide uppercase">{label}</span>
			{#if provider}<span>· {provider}</span>{/if}
			<span class="text-destructive">failed</span>
			<span class="group-open:hidden">view error</span>
			<span class="hidden group-open:inline">hide error</span>
		</summary>
		<div class="mt-2 space-y-1 rounded-xl border bg-card p-4 wrap-anywhere">
			{#if job.usage}<p>{job.usage.model}</p>{/if}
			<p class="text-sm whitespace-pre-wrap text-card-foreground">{failure}</p>
		</div>
	</details>
{:else}
	<div class="flex items-center gap-2 text-xs text-muted-foreground" data-testid="dispatch-settled">
		{#if job.status === 'error'}<X class="size-3.5 text-destructive" />{:else}<Check
				class="size-3.5"
			/>{/if}
		<span class="font-medium tracking-wide uppercase">{label}</span>
		<span>{job.status === 'error' ? 'failed' : 'finished'}</span>
	</div>
{/if}
