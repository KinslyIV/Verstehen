<script lang="ts">
	import * as Message from '#lib/components/ui/message/index.js';
	import MarkdownBlock from './markdown-block.svelte';
	import { BlockSplitter } from './blocks';
	import { StreamingMathDelimiters, transformSettledMathDelimiters } from './math-delims';
	import { StreamBuffer } from './stream-buffer.svelte';
	import 'katex/dist/katex.min.css';
	import './markdown.css';
	let { content, streaming = true }: { content: string; streaming?: boolean } = $props();
	const text = $derived(content);
	const mathDelimiters = new StreamingMathDelimiters();
	const target = $derived(
		streaming ? mathDelimiters.transform(text) : transformSettledMathDelimiters(text)
	);
	// svelte-ignore state_referenced_locally
	const buffer = new StreamBuffer(target);
	const splitter = new BlockSplitter();
	const blocks = $derived(splitter.split(buffer.text, streaming));
	$effect(() => buffer.update(target, streaming));
	$effect(() => () => buffer.destroy());
</script>

<Message.Root>
	<Message.Content>
		<div class="markdown min-w-0 text-sm leading-7">
			{#each blocks as source, index (index)}<MarkdownBlock
					{source}
					mathTransformed
					streaming={streaming && index === blocks.length - 1}
				/>{/each}
		</div>
	</Message.Content>
</Message.Root>
