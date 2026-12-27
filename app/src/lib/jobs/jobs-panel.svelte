<script lang="ts">
	import { FileText, Pencil, Search, Square, SquareMousePointer, Waypoints } from '@lucide/svelte';
	import { abortExtraction, abortJob, ApiError, type JobRecord } from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import JobPreview from './job-preview.svelte';
	import JobRestart from './job-restart.svelte';
	import type { JobsFeed } from './feed.svelte.js';
	import {
		elapsedSeconds,
		formatElapsed,
		jobCostLabel,
		jobTitle,
		totalCostLabel,
		workerLabel
	} from './jobs.js';

	let { feed, title }: { feed: JobsFeed; title: string } = $props();
	const icons = { research: Search, demo: SquareMousePointer, visual: Pencil, pdf: FileText };
	const jobs = $derived([
		...feed.running,
		...feed.jobs.filter((job) => job.status !== 'running').reverse()
	]);
	let openJob = $state<string>();
	let preview = $state<ReturnType<typeof JobPreview>>();
	let restart = $state<ReturnType<typeof JobRestart>>();

	function ownerLabel(job: JobRecord) {
		if (job.here) return clientMode() === 'remote' ? 'Server' : 'This laptop';
		return job.owner ?? 'Other device';
	}

	function wait(job: JobRecord) {
		if (job.status !== 'running') return job.wait_reason;
		if (job.owner_connected && !job.here) return 'Remote owner connected';
		if (job.restart_after) {
			return Date.parse(job.restart_after) > feed.now
				? 'Owner offline · waiting for a minute without progress'
				: 'Owner offline · ready to restart here';
		}
	}

	let abortStates = $state<Record<string, 'pending' | 'failed'>>({});
	let extractionAborts = $state<Record<string, 'pending' | 'failed'>>({});

	async function endExtraction(runId: string, source: string) {
		extractionAborts[runId] = 'pending';
		try {
			await abortExtraction(source);
			delete extractionAborts[runId];
		} catch {
			extractionAborts[runId] = 'failed';
			return;
		}
		await feed.refreshExtractions();
	}

	async function end(id: string) {
		abortStates[id] = 'pending';
		try {
			await abortJob(id, feed.sessionId);
		} catch (error) {
			if (!(error instanceof ApiError) || (error.status !== 404 && error.status !== 409)) {
				abortStates[id] = 'failed';
				return;
			}
			delete abortStates[id];
		}
		await feed.refresh();
	}
</script>

<section data-testid="jobs-section" aria-label="Background agents" class="flex h-full flex-col">
	<div class="flex shrink-0 items-center gap-2 px-5 pt-4 pb-2 text-sm font-medium text-foreground">
		Background agents
		{#if feed.running.length}<span class="ml-auto tabular-nums" data-testid="jobs-total-cost">
				{totalCostLabel(feed.running)}
			</span>{/if}
	</div>
	<div class="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-3 pb-3">
		{#if !feed.extractions.length && !jobs.length}
			<p class="px-2 text-sm leading-6 text-muted-foreground">
				Research, figures, demos and other background work will appear here.
			</p>
		{/if}
		{#each feed.extractions as run (run.id)}
			{@const abort = extractionAborts[run.id]}
			<div
				data-testid="extraction-row"
				class="relative rounded-lg px-2 py-2 text-[13px] transition-colors hover:bg-accent"
			>
				<div class="flex w-full items-center gap-2 pr-9">
					<Waypoints class="size-3.5 shrink-0 text-muted-foreground" />
					<span class="min-w-0 flex-1">
						<span class="block truncate font-medium text-card-foreground">{run.title}</span>
						<span class="block truncate text-muted-foreground" data-testid="extraction-phase">
							Extraction — {run.phase}
						</span>
					</span>
					<span
						class="shrink-0 text-muted-foreground tabular-nums"
						data-testid="extraction-elapsed"
					>
						{formatElapsed(Math.max(0, Math.round((feed.now - run.started_at) / 1000)))}
					</span>
				</div>
				<button
					type="button"
					data-testid="extraction-end"
					disabled={abort === 'pending'}
					title={abort === 'failed' ? 'Abort failed — try again' : 'End this extraction'}
					aria-label="End extraction in {run.title}"
					class="absolute top-2 right-1 grid size-8 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive disabled:opacity-50"
					onclick={() => void endExtraction(run.id, run.session_id)}
				>
					<Square class="size-3" />
				</button>
			</div>
		{/each}
		{#each jobs as job (job.id)}
			{@const Icon = icons[job.kind]}
			{@const label = workerLabel[job.kind]}
			{@const running = job.status === 'running'}
			{@const reason = wait(job)}
			{@const canRestart =
				running &&
				!job.owner_connected &&
				job.restart_after &&
				Date.parse(job.restart_after) <= feed.now}
			{@const state = running ? abortStates[job.id!] : undefined}
			{@const name = jobTitle(job)}
			{@const status =
				job.status === 'done'
					? 'Finished'
					: job.delivery?.kind === 'abort'
						? 'Cancelled'
						: 'Failed'}
			<div
				data-testid="job-row"
				class="relative rounded-lg px-2 py-2 text-[13px] transition-colors hover:bg-accent"
			>
				<button
					type="button"
					aria-expanded={openJob === job.id}
					class="flex w-full items-center gap-2 text-left"
					class:pr-9={running}
					onclick={() => (openJob = openJob === job.id ? undefined : job.id)}
				>
					<Icon class="size-3.5 shrink-0 text-muted-foreground" />
					<span class="min-w-0 flex-1">
						<span class="block truncate font-medium text-card-foreground" title={name}>{name}</span>
						<span
							class="block truncate text-muted-foreground"
							title={running ? job.activity : label}
						>
							{running ? job.activity || label : label} · {ownerLabel(job)}
						</span>
					</span>
					<span class="flex shrink-0 items-center gap-2 text-muted-foreground tabular-nums">
						<span data-testid="job-cost">{jobCostLabel(job)}</span>
						{#if running}
							<span data-testid="job-elapsed">{formatElapsed(elapsedSeconds(job, feed.now))}</span>
						{:else}
							<span class:text-destructive={status === 'Failed'}>{status}</span>
						{/if}
					</span>
				</button>
				{#if running}
					<button
						type="button"
						data-testid="job-end"
						disabled={state === 'pending'}
						title={state === 'failed' ? 'Abort failed — try again' : 'End this background process'}
						aria-label={`End ${label} in ${title}`}
						class="absolute top-2 right-1 grid size-8 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive disabled:opacity-50"
						onclick={() => void end(job.id!)}
					>
						<Square class="size-3" />
					</button>
				{/if}
				{#if openJob === job.id}
					<div
						data-testid="job-detail"
						class="mt-1 flex flex-col gap-1 rounded-lg bg-accent/40 p-2 text-muted-foreground"
					>
						<div class="mb-1.5 flex items-center gap-2">
							<Icon class="size-3.5" />
							<span class="font-medium">{label}</span>
							<span class="ml-auto tabular-nums">
								{running ? formatElapsed(elapsedSeconds(job, feed.now)) : status}
							</span>
						</div>
						<div class="wrap-anywhere text-card-foreground">{name}</div>
						{#if running && job.activity}<div class="wrap-anywhere">{job.activity}</div>
						{:else if job.error}<div class="wrap-anywhere">{job.error}</div>{/if}
						<div class="flex justify-between gap-2">
							<span>Cost</span><span class="text-card-foreground tabular-nums">
								{jobCostLabel(job)}
							</span>
						</div>

						{#if job.usage}
							<div class="flex justify-between gap-2">
								<span>Model</span><span class="truncate text-card-foreground">
									{job.usage.model}
								</span>
							</div>
							<div class="flex justify-between gap-2">
								<span>Steps</span><span class="text-card-foreground tabular-nums">
									{job.usage.steps}
								</span>
							</div>
						{/if}
					</div>
				{/if}
				{#if reason || canRestart || job.status === 'done'}
					<div class="mt-1 flex flex-wrap items-center gap-2 pl-5 text-xs text-muted-foreground">
						{#if reason}<span>{reason}</span>{/if}
						{#if canRestart}
							<Button size="sm" variant="outline" onclick={() => restart?.show(job)}>
								Restart here
							</Button>
						{/if}
						{#if job.status === 'done' && job.result}
							<Button size="sm" variant="outline" onclick={() => preview?.show(job)}>
								Preview result
							</Button>
						{/if}
					</div>
				{/if}
				{#if state}<p role="status" class="mt-1 text-muted-foreground">
						{state === 'failed' ? 'Abort failed — try again' : 'Stopping…'}
					</p>{/if}
			</div>
		{/each}
	</div>
</section>

<JobPreview bind:this={preview} />
<JobRestart bind:this={restart} sessionId={feed.sessionId} onchanged={() => feed.refresh()} />
