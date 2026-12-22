<script lang="ts">
	import { guideOffset } from './sidebar-indent.js';

	let { depth }: { depth: number } = $props();
</script>

{#each { length: depth }, level (level)}
	<span
		aria-hidden="true"
		data-sidebar-guide
		class="pointer-events-none absolute inset-y-0 w-px bg-sidebar-border/70"
		style:left={guideOffset(level)}
	></span>
{/each}
