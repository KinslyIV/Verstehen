<script lang="ts">
	import { Download, Maximize2, Minimize2 } from '@lucide/svelte';
	import { downloadFile, slugFilename } from './download.js';
	import InvertSwitch from './invert-switch.svelte';

	let {
		title,
		html,
		inverted,
		oninvert,
		zoomed,
		ontogglezoom
	}: {
		title: string;
		html: string;
		inverted: boolean;
		oninvert: (value: boolean) => void;
		zoomed: boolean;
		ontogglezoom: () => void;
	} = $props();
</script>

<div class="flex shrink-0 items-center gap-1.5">
	<InvertSwitch checked={inverted} label="Invert demo brightness" onchange={oninvert} />
	<button
		type="button"
		aria-label={zoomed ? 'Close zoomed demo' : 'Zoom demo'}
		title={zoomed ? 'Close' : 'Zoom'}
		onclick={ontogglezoom}
		data-testid="demo-zoom"
		class="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
	>
		{#if zoomed}<Minimize2 class="size-3.5" />{:else}<Maximize2 class="size-3.5" />{/if}
	</button>
	<button
		type="button"
		aria-label="Download demo as HTML"
		title="Download as HTML"
		onclick={() => downloadFile(`${slugFilename(title)}.html`, html, 'text/html')}
		data-testid="demo-download"
		class="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
	>
		<Download class="size-3.5" />
	</button>
</div>
