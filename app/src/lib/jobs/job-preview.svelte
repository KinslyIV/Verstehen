<script lang="ts">
	import { X } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import type { Entry, JobRecord } from '#lib/api/client.js';
	import MarkerCard from './marker-card.svelte';
	import { jobTitle } from './jobs.js';

	let dialog = $state<HTMLDialogElement>();
	let job = $state<JobRecord>();
	let inverted = $state(false);
	const entry = $derived<Entry | undefined>(
		job && {
			kind: 'marker',
			marker_type: 'subagent-steer',
			content: '',
			display: true,
			details: { kind: job.kind, result: job.result }
		}
	);

	export function show(record: JobRecord) {
		job = record;
		inverted = false;
		dialog?.showModal();
	}
</script>

<dialog
	bind:this={dialog}
	aria-label="Job result preview"
	onclose={() => (job = undefined)}
	class="inset-0 m-0 size-full max-h-none max-w-none flex-col overflow-hidden bg-background text-foreground backdrop:bg-black/60 open:flex md:m-auto md:h-auto md:max-h-[85dvh] md:max-w-4xl md:rounded-xl md:border"
>
	{#if job && entry}
		<header class="flex shrink-0 items-center gap-3 border-b px-4 py-2">
			<h2 class="min-w-0 flex-1 truncate font-medium">{jobTitle(job)}</h2>
			<Button
				variant="ghost"
				size="icon"
				aria-label="Close preview"
				onclick={() => dialog?.close()}
			>
				<X />
			</Button>
		</header>
		<div class="min-h-0 flex-1 overflow-y-auto p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
			<MarkerCard {entry} {inverted} oninvert={(next) => (inverted = next)} preview />
		</div>
	{/if}
</dialog>
