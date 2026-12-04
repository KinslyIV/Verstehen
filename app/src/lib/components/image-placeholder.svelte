<script lang="ts">
	import type { Snippet } from 'svelte';

	/** Holds the space an image of this size will take (at most full width and 60vh tall) while it loads. */
	let { width, height, children }: { width: number; height: number; children: Snippet } = $props();
</script>

<div
	role="status"
	class="flex max-w-full items-center justify-center rounded-lg bg-muted/40 text-sm text-muted-foreground"
	style:aspect-ratio={`${width} / ${height}`}
	style:width={`min(${width}px, calc(60vh * ${width} / ${height}))`}
	data-testid="image-placeholder"
>
	{@render children()}
</div>
