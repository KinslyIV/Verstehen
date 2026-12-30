<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import { getSessionCoverage, type SessionCoverage } from '#lib/api/client.js';
	import { formatTokens } from './costs.js';
	import { coverageState } from './coverage.js';
	import ExtractNowButton from './extract-now-button.svelte';
	import { runPolledRead } from './serial-read.js';

	let { sessionId }: { sessionId: string } = $props();
	let coverage = $state<SessionCoverage | null>(null);
	let statusReadFailed = $state(false);
	const view = $derived(coverage && coverageState(coverage, false));

	let load: () => Promise<void> = () => Promise.resolve();

	$effect(() => {
		const id = sessionId;
		coverage = null;
		statusReadFailed = false;
		const controller = new AbortController();
		let disposed = false;
		const poll = runPolledRead(
			async () => {
				try {
					const next = await getSessionCoverage(id, controller.signal);
					if (disposed) return;
					statusReadFailed = false;
					coverage = next;
				} catch {
					if (!disposed) statusReadFailed = true;
				}
			},
			() => coverage?.running === true
		);
		load = poll.load;
		const onExtractionsChanged = () => void poll.load();
		void poll.load();
		window.addEventListener('verstehen:extractions-changed', onExtractionsChanged);
		return () => {
			disposed = true;
			poll.stop();
			controller.abort(ABORTED);
			window.removeEventListener('verstehen:extractions-changed', onExtractionsChanged);
		};
	});
</script>

{#if coverage && view}
	<div data-testid="ctx-coverage" class="flex flex-col gap-1 px-2 pt-1 pb-2 text-xs">
		{#if view.state === 'running'}
			<span
				class="flex items-center gap-1.5 text-muted-foreground"
				data-testid="ctx-coverage-running"
			>
				<span class="size-1.5 animate-pulse rounded-full bg-foreground/70" aria-hidden="true"
				></span>
				extracting…
			</span>
		{:else if view.state === 'complete'}
			<span class="text-muted-foreground">fully extracted</span>
		{:else}
			<span class="flex flex-col">
				<span class="text-foreground tabular-nums">{formatTokens(view.tokens)} tok uncovered</span>
				<span class="text-muted-foreground tabular-nums">
					{view.messages} message{view.messages === 1 ? '' : 's'} unextracted
				</span>
			</span>
		{/if}
		<ExtractNowButton
			{sessionId}
			busy={coverage.running}
			complete={view.state === 'complete'}
			testid="ctx-extract"
			failure={coverage.failure_reason}
			unreadable={coverage.unreadable_reason}
			lastFoldedAt={coverage.last_folded_at}
			statusError={statusReadFailed ? 'Could not refresh extraction status.' : null}
			onstarted={() => load()}
		/>
	</div>
{/if}
