<script lang="ts">
	import type { Snippet } from 'svelte';
	import { setRowState } from '#lib/components/ui/message-scroller/row-window.js';

	/** One transcript entry: tells its scroller items the entry, and whether they always stay mounted. */
	let {
		entryId,
		kept,
		children
	}: { entryId: string | undefined; kept: boolean; children: Snippet } = $props();
	setRowState(() => ({ entryId, kept }));
</script>

{@render children()}
