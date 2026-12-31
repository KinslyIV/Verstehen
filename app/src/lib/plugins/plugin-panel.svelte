<script lang="ts">
	import { untrack } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { plugins } from './plugins.svelte.js';
	import { mountSurface } from './surface.js';

	let {
		pluginId,
		panelId,
		sessionId,
		itemId,
		ontaken
	}: {
		pluginId: string;
		panelId: string;
		sessionId: string;
		/** An item the learner asked to open; the panel hears it once and `ontaken` clears it. */
		itemId?: string;
		ontaken(): void;
	} = $props();
	let container = $state<HTMLElement>();
	let failure = $state<string | null>(null);
	let mounted = $state(false);
	const selectors = new SvelteSet<(itemId: string) => void>();

	const panel = $derived(
		plugins.runtimes.get(pluginId)?.panels.find((item) => item.id === panelId)
	);

	/** Mounted again when the plugin's panel or the session changes; the plugin cleans up before each. */
	$effect(() => {
		const target = container;
		const current = panel;
		const session = sessionId;
		if (!target || !current) return;
		failure = null;
		const first = untrack(() => itemId);
		const stop = mountSurface(
			target,
			(child, signal) =>
				current.mount(child, {
					sessionId: session,
					itemId: first,
					signal,
					onSelectItem: (listener) => {
						selectors.add(listener);
						return () => selectors.delete(listener);
					}
				}),
			(message) => (failure = message)
		);
		mounted = true;
		return () => {
			mounted = false;
			selectors.clear();
			stop();
		};
	});

	$effect(() => {
		const requested = itemId;
		if (!requested || !mounted) return;
		untrack(() => {
			for (const listener of [...selectors]) {
				try {
					listener(requested);
				} catch (error) {
					console.error('Plugin panel item listener failed', error);
				}
			}
			ontaken();
		});
	});
</script>

<div class="h-full overflow-y-auto" data-testid="plugin-panel">
	<div bind:this={container} class="min-h-full"></div>
	{#if failure}<p
			class="p-4 text-xs text-destructive"
			role="alert"
			data-testid="plugin-panel-failure"
		>
			{failure}
		</p>{/if}
</div>
