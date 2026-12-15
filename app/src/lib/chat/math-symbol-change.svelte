<script lang="ts">
	import LatexGlyph from '#lib/graph/latex-glyph.svelte';
	import type { MathSymbolEntry, Preview } from './settings-proposal.js';

	let { preview }: { preview: Extract<Preview, { kind: 'math_symbol' }> } = $props();
	const { current, proposed } = $derived(preview);
</script>

{#snippet entry(symbol: MathSymbolEntry, muted = false)}
	<div class="flex flex-wrap items-center gap-2 {muted ? 'text-muted-foreground' : ''}">
		<LatexGlyph command={symbol.latex} class="flex min-w-8 justify-center" />
		<span class="font-medium">{symbol.name}</span>
		<code class="text-xs text-muted-foreground">{symbol.latex}</code>
		{#if symbol.aliases.length}
			<span class="text-xs text-muted-foreground">({symbol.aliases.join(', ')})</span>
		{/if}
	</div>
{/snippet}

<div data-testid="settings-proposal-math-symbol" class="space-y-1 text-sm">
	{#if current && proposed}
		{@render entry(current, true)}
		<div class="flex items-center gap-1.5">
			<span aria-hidden="true" class="text-muted-foreground">→</span>
			<span class="sr-only">changes to</span>
			{@render entry(proposed)}
		</div>
	{:else if proposed}
		{@render entry(proposed)}
	{:else if current}
		{@render entry(current, true)}
	{/if}
</div>
