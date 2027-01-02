<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import { LoaderCircle } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { getSyncStatus, streamNotifications, type SyncStatusResponse } from '#lib/api/client.js';
	import { live } from '#lib/api/live.svelte.js';
	import { settingsOverlay } from '#lib/layout/settings-overlay.svelte.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { syncBadgeLabels, syncDotClasses } from '#lib/components/sync-status.js';

	let status = $state<SyncStatusResponse | null>(null);
	let requestNumber = 0;

	async function refresh(signal?: AbortSignal) {
		const ticket = ++requestNumber;
		try {
			const result = await getSyncStatus(signal);
			if (ticket === requestNumber && !signal?.aborted) {
				status = result;
			}
		} catch {
			// Ignore transient status fetch errors in the quiet sidebar indicator.
		}
	}

	onMount(() => {
		const lifetime = new AbortController();
		void refresh(lifetime.signal);
		void live.follow(
			(signal, opened) =>
				streamNotifications(
					(event) => {
						if (event.type === 'sync-status-changed') void refresh(lifetime.signal);
					},
					signal,
					opened
				),
			() => void refresh(lifetime.signal),
			lifetime.signal
		);
		return () => {
			lifetime.abort(ABORTED);
		};
	});
</script>

{#if status?.enabled}
	<Button
		href={`${resolve('/settings')}?section=sync`}
		variant="ghost"
		class="h-8 justify-start gap-2 px-2 text-[13px] text-muted-foreground hover:bg-sidebar-accent hover:text-foreground coarse:min-h-11"
		data-testid="sync-badge"
		onclick={(event: MouseEvent) => {
			if (
				layout.tier === 'phone' ||
				event.metaKey ||
				event.ctrlKey ||
				event.shiftKey ||
				event.altKey ||
				event.button !== 0
			)
				return;
			event.preventDefault();
			settingsOverlay.show('sync');
		}}
	>
		{#if status.status === 'syncing'}
			<LoaderCircle class="size-3.5 animate-spin text-primary" aria-hidden="true" />
		{:else}
			<span
				class={`size-2 shrink-0 rounded-full ${syncDotClasses[status.status]}`}
				aria-hidden="true"
			></span>
		{/if}
		<span class="truncate text-xs">{syncBadgeLabels[status.status]}</span>
	</Button>
{/if}
