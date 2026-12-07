<script lang="ts">
	import { getSessionCoverage, type SessionCoverage } from '#lib/api/client.js';
	import { formatTokens } from './costs.js';
	import { coverageState } from './coverage.js';
	import ExtractNowButton from './extract-now-button.svelte';

	let { sessionId }: { sessionId: string } = $props();
	let coverage = $state<SessionCoverage | null>(null);
	let statusReadFailed = $state(false);
	const view = $derived(coverage && coverageState(coverage, false));

	interface LoadState {
		sessionId: string;
		active: Promise<void> | null;
		queued: Promise<void> | null;
		controller: AbortController;
		disposed: boolean;
	}

	let currentLoadState: LoadState | null = null;

	function load(): Promise<void> {
		const state = currentLoadState;
		if (!state || state.disposed) return Promise.resolve();
		if (state.queued) return state.queued;

		const read = async () => {
			if (state.disposed || currentLoadState !== state) return;
			state.queued = null;
			try {
				const next = await getSessionCoverage(state.sessionId, state.controller.signal);
				if (state.disposed || currentLoadState !== state) return;
				statusReadFailed = false;
				coverage = next;
			} catch {
				if (state.disposed || currentLoadState !== state) return;
				statusReadFailed = true;
			}
		};

		const startRead = () => {
			const active = read().finally(() => {
				if (state.active === active) state.active = null;
			});
			state.active = active;
			return active;
		};

		if (!state.active) return startRead();
		state.queued = state.active.then(startRead);
		return state.queued;
	}

	$effect(() => {
		const id = sessionId;
		coverage = null;
		statusReadFailed = false;
		const state: LoadState = {
			sessionId: id,
			active: null,
			queued: null,
			controller: new AbortController(),
			disposed: false
		};
		currentLoadState = state;
		const onExtractionsChanged = () => void load();
		void load();
		window.addEventListener('verstehen:extractions-changed', onExtractionsChanged);
		return () => {
			state.disposed = true;
			state.controller.abort();
			if (currentLoadState === state) currentLoadState = null;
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
			onstarted={load}
		/>
	</div>
{/if}
