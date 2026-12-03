<script lang="ts">
	import * as Message from '#lib/components/ui/message/index.js';
	import MarkdownBlock from './markdown-block.svelte';
	import { BlockSplitter } from './blocks';
	import { transformMathDelimiters } from './math-delims';
	import { StreamBuffer } from './stream-buffer.svelte';
	import 'katex/dist/katex.min.css';
	import './markdown.css';
	let { content, streaming = true }: { content: string; streaming?: boolean } = $props();
	// svelte-ignore state_referenced_locally
	const buffer = new StreamBuffer(content);
	const splitter = new BlockSplitter();
	const blocks = $derived(splitter.split(transformMathDelimiters(buffer.text), streaming));
	$effect(() => buffer.update(content, streaming));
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
