<script lang="ts">
	import {
		INITIAL_DEMO_BRIDGE_STATE,
		demoSrcDoc,
		isDemoEscape,
		reduceDemoBridgeState,
		type DemoBridgeState
	} from './jobs.js';

	let {
		html,
		title,
		inverted = false,
		fill = false,
		height = $bindable(null),
		onescape,
		onsenderror
	}: {
		html: string;
		title: string;
		inverted?: boolean;
		/** Fill the parent's height instead of growing to the demo's own height. */
		fill?: boolean;
		/** The demo's own height as it last reported it, kept by the owner across remounts. */
		height?: number | null;
		onescape?: () => void;
		onsenderror?: (text: string) => void;
	} = $props();
	let frame = $state<HTMLIFrameElement>();
	let bridge = $state<DemoBridgeState>(INITIAL_DEMO_BRIDGE_STATE);
	const srcdoc = $derived(demoSrcDoc(html));

	function receive(event: MessageEvent) {
		if (!frame || event.source !== frame.contentWindow) return;
		if (isDemoEscape(event.data)) onescape?.();
		else {
			bridge = reduceDemoBridgeState(bridge, event.data);
			if (bridge.height !== null) height = bridge.height;
		}
	}
</script>

<svelte:window onmessage={receive} />

{#if bridge.error}
	<div
		class="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive"
		data-testid="demo-error-chip"
	>
		<span class="font-medium">This demo threw an error</span>
		<span class="min-w-0 flex-1 truncate font-mono text-xs" title={bridge.error}>
			{bridge.error}
		</span>
		{#if onsenderror}<button
				type="button"
				class="rounded-md border border-destructive/40 px-2 py-1 text-xs font-medium hover:bg-destructive/15"
				onclick={() => onsenderror(`The demo "${title}" threw an error: ${bridge.error}`)}
			>
				Send to teacher
			</button>{/if}
	</div>
{/if}
<iframe
	bind:this={frame}
	{title}
	sandbox="allow-scripts"
	{srcdoc}
	scrolling={fill ? 'auto' : 'no'}
	class={fill ? 'h-full w-full bg-white' : 'mt-2 box-content w-full rounded-lg border bg-white'}
	style={fill ? undefined : `height: ${height ?? 360}px`}
	style:filter={inverted ? 'invert(1) hue-rotate(180deg)' : undefined}
	data-testid="demo-iframe"
></iframe>
