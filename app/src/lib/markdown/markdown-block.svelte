<script lang="ts">
	import { setContext } from 'svelte';
	import Nodes from './nodes.svelte';
	import { parseMarkdown } from './pipeline';
	import { streamingContextKey } from './streaming-context';
	let {
		source,
		streaming,
		mathTransformed = false
	}: { source: string; streaming: boolean; mathTransformed?: boolean } = $props();
	const tree = $derived(parseMarkdown(source, streaming, { mathTransformed }));
	setContext(streamingContextKey, () => streaming);
</script>

<Nodes nodes={tree.children} />
