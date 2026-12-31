<script lang="ts">
	import { cn } from '#lib/utils.js';

	let { svg, class: className }: { svg: string; class?: string } = $props();
	const classes = $derived(cn('inline-flex size-4 items-center justify-center', className));
</script>

<!-- eslint-disable-next-line svelte/no-at-html-tags -- the plugin's own trusted SVG markup -->
<span class={classes} aria-hidden="true">{@html svg}</span>
