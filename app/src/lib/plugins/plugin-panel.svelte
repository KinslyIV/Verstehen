<script lang="ts">
	import { untrack } from 'svelte';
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

	/** What one mount of the panel has heard: its listeners and a selection nobody listened to yet. */
	interface Mounted {
		listeners: Set<(itemId: string) => void>;
		held?: string;
		/** The item the mount started with, which its listeners must not hear again. */
		initial?: string;
		ended: boolean;
	}
	let current: Mounted | undefined;

	const panel = $derived(
		plugins.runtimes.get(pluginId)?.panels.find((item) => item.id === panelId)
	);

	function hear(listener: (itemId: string) => void, itemId: string) {
		try {
			listener(itemId);
		} catch (error) {
			console.error('Plugin panel item listener failed', error);
		}
	}

	/** Mounted again when the plugin's panel or the session changes; the plugin cleans up before each. */
	$effect(() => {
		const target = container;
		const registration = panel;
		const session = sessionId;
		if (!target || !registration) return;
		failure = null;
		const first = untrack(() => itemId);
		const mount: Mounted = { listeners: new Set(), initial: first, ended: false };
		current = mount;
		const stop = mountSurface(
			target,
			(child, signal) =>
				registration.mount(child, {
					sessionId: session,
					itemId: first,
					signal,
					onSelectItem: (listener) => {
						if (mount.ended || signal.aborted) return () => {};
						mount.listeners.add(listener);
						if (mount.held !== undefined) {
							const held = mount.held;
							mount.held = undefined;
							hear(listener, held);
						}
						return () => mount.listeners.delete(listener);
					}
				}),
			(message) => (failure = message)
		);
		mounted = true;
		return () => {
			mounted = false;
			mount.ended = true;
			mount.listeners.clear();
			if (current === mount) current = undefined;
			stop();
		};
	});

	$effect(() => {
		const requested = itemId;
		if (!requested || !mounted) return;
		untrack(() => {
			const mount = current;
			if (mount && requested !== mount.initial) {
				if (mount.listeners.size)
					for (const listener of [...mount.listeners]) hear(listener, requested);
				else mount.held = requested;
			}
			if (mount) mount.initial = undefined;
			ontaken();
		});
	});
</script>

<div class="h-full overflow-y-auto" data-testid="plugin-panel">
	<!-- A real height, so a plugin can fill the panel with `height: 100%`; taller content scrolls. -->
	<div bind:this={container} class={failure ? undefined : 'h-full *:h-full'}></div>
	{#if failure}<p
			class="p-4 text-xs text-destructive"
			role="alert"
			data-testid="plugin-panel-failure"
		>
			{failure}
		</p>{/if}
</div>
