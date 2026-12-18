<script lang="ts">
	import { cn } from '#lib/utils.js';
	import MarkdownBlock from './markdown-block.svelte';
	import 'katex/dist/katex.min.css';
	import './markdown.css';
	let { content, class: className }: { content: string; class?: string } = $props();
</script>

<div class={cn('markdown learner-markdown min-w-0 wrap-anywhere', className)}>
	<MarkdownBlock source={content} streaming={false} />
</div>
