<script module lang="ts">
	import type { RootContent } from 'hast';

	const proseTags = new Set([
		'p',
		'h1',
		'h2',
		'h3',
		'h4',
		'h5',
		'h6',
		'ul',
		'ol',
		'li',
		'strong',
		'b',
		'em',
		'i',
		'del',
		's',
		'code',
		'br',
		'hr'
	]);

	function simpleProse(node: RootContent): boolean {
		if (node.type !== 'element') return node.type === 'text';
		if (Array.isArray(node.properties.className) && node.properties.className.includes('katex'))
			return true;
		return (
			proseTags.has(node.tagName) &&
			Object.keys(node.properties).every((key) => key === 'className' || key === 'start') &&
			node.children.every(simpleProse)
		);
	}
</script>

<script lang="ts">
	import { setContext, untrack } from 'svelte';
	import { toHtml } from 'hast-util-to-html';
	import Nodes from './nodes.svelte';
	import { parseMarkdown } from './pipeline';
	import { streamingContextKey } from './streaming-context';
	let {
		source,
		streaming,
		mathTransformed = false
	}: { source: string; streaming: boolean; mathTransformed?: boolean } = $props();
	const tree = $derived(parseMarkdown(source, streaming, { mathTransformed }));
	/** Keeps the text nodes of a live block mounted when it settles. */
	const settledOnMount = untrack(() => !streaming);
	const html = $derived(
		settledOnMount && !streaming && tree.children.every(simpleProse) ? toHtml(tree) : null
	);
	setContext(streamingContextKey, () => streaming);
</script>

{#if html !== null}
	{@html html}
{:else}
	<Nodes nodes={tree.children} />
{/if}
