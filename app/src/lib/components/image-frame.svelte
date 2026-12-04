<script lang="ts">
	import type { Snippet } from 'svelte';

	let {
		width,
		height,
		status,
		children
	}: { width: number; height: number; status?: string; children: Snippet } = $props();
</script>

<div
	class="image-frame"
	style:aspect-ratio={`${width} / ${height}`}
	style:width={`min(${width}px, ${(60 * width) / height}vh)`}
	data-testid="image-frame"
>
	{#if status}
		<div
			role="status"
			class="grid place-items-center overflow-hidden rounded-lg bg-muted/40 text-center text-sm text-muted-foreground"
			data-testid="image-placeholder"
		>
			{status}
		</div>
	{:else}
		<div>
			{@render children()}
		</div>
	{/if}
</div>

<style>
	.image-frame {
		position: relative;
		max-width: 100%;
	}

	.image-frame > div {
		position: absolute;
		inset: 0;
	}
</style>
