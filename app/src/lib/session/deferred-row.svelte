<script lang="ts">
	import type { Snippet } from 'svelte';
	import { setRowState } from '#lib/components/ui/message-scroller/deferred.js';

	/** One transcript entry; while `deferred`, its scroller items mount empty and render their content
	 * later. An `eager` entry, among the newest, skips the off-screen placeholder so it opens at its size. */
	let {
		entryId,
		deferred,
		eager = false,
		children
	}: { entryId?: string; deferred: boolean; eager?: boolean; children: Snippet } = $props();
	setRowState(() => ({ entryId, deferred, eager }));
</script>

{@render children()}
