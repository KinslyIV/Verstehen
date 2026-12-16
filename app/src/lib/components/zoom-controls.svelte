<script lang="ts">
	import { Maximize, Minus, Plus } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import type { PanZoom } from './pan-zoom.svelte.js';

	let { panZoom, label }: { panZoom: PanZoom; label: string } = $props();
</script>

<Button
	variant="ghost"
	size="icon-sm"
	aria-label="Zoom out"
	title="Zoom out"
	onclick={() => panZoom.zoomBy(1 / 1.25)}
>
	<Minus />
</Button>
<Button
	variant="ghost"
	size="icon-sm"
	aria-label={`Fit ${label} to screen`}
	title={`Fit ${label} to screen`}
	onclick={() => panZoom.fit()}
>
	<Maximize />
</Button>
<Button
	variant="ghost"
	size="icon-sm"
	aria-label="Zoom in"
	title="Zoom in"
	onclick={() => panZoom.zoomBy(1.25)}
>
	<Plus />
</Button>
