<script lang="ts">
	import { untrack } from 'svelte';
	import CopyButton from './copy-button.svelte';
	import { cachedHighlight, highlightCode } from './code-highlight';
	import { displayLines, type HighlightedCode } from './code-lines';
	let {
		source,
		language,
		meta = ''
	}: { source: string; language: string; meta?: string } = $props();
	let highlighted = $state.raw<HighlightedCode | null>(null);
	let wanted: { source: string; language: string } | null = null;
	let highlighting = false;
	const lines = $derived(displayLines(source, language, highlighted));
	let start = $derived(Math.max(1, Number(/startLine=(\d+)/.exec(meta)?.[1] ?? 1)));
	let numbers = $derived(!/\bnoLineNumbers\b/.test(meta));

	async function highlightWanted() {
		if (highlighting) return;
		highlighting = true;
		try {
			while (
				wanted &&
				(highlighted?.source !== wanted.source || highlighted.language !== wanted.language)
			) {
				const { source, language } = wanted;
				highlighted = cachedHighlight(source, language) ?? (await highlightCode(source, language));
			}
		} finally {
			highlighting = false;
		}
	}

	$effect(() => {
		wanted = { source, language };
		untrack(highlightWanted);
	});
</script>

<div
	class="code-block my-4 overflow-hidden rounded-lg border border-border bg-muted/30"
	data-testid="md-code"
	data-language={language}
>
	<div
		class="flex items-center justify-between border-b border-border px-3 py-1"
		data-selection-skip
	>
		<span class="text-xs text-muted-foreground">{language || 'text'}</span><CopyButton
			text={source}
			label="Copy code"
		/>
	</div>
	<pre class="overflow-x-auto p-3 text-xs leading-6"><code
			>{#each lines as line, i (i)}<span class="code-line"
					>{#if numbers}<span
							class="mr-4 inline-block min-w-5 text-right text-muted-foreground select-none"
							aria-hidden="true">{start + i}</span
						>{/if}{#each line as token, j (j)}<span
							style:color={token.htmlStyle?.color}
							style:--shiki-dark={token.htmlStyle?.['--shiki-dark']}>{token.content}</span
						>{/each}</span
				>{/each}</code
		></pre>
</div>

<style>
	.code-line {
		display: block;
		min-height: 1.5rem;
	}
	:global(.dark) .code-line span {
		color: var(--shiki-dark, inherit) !important;
	}
</style>
