<script lang="ts">
	import TerminalSwatches from '#lib/code/terminal-swatches.svelte';
	import { sameColors, terminalFontText, type Preview } from './settings-proposal.js';

	let { preview }: { preview: Extract<Preview, { kind: 'terminal_appearance' }> } = $props();
	const { current, proposed } = $derived(preview);
	const rows = $derived([
		{
			label: 'Font',
			before: terminalFontText(current.font_family),
			after: terminalFontText(proposed.font_family)
		},
		{ label: 'Size', before: `${current.font_size} px`, after: `${proposed.font_size} px` },
		{
			label: 'Ligatures',
			before: current.ligatures ? 'On' : 'Off',
			after: proposed.ligatures ? 'On' : 'Off'
		}
	]);
</script>

<div data-testid="settings-proposal-terminal" class="space-y-1">
	{#each rows as row (row.label)}
		<p class="wrap-anywhere">
			<span class="text-muted-foreground">{row.label}:</span>
			{#if row.before !== row.after}
				<span class="text-muted-foreground">{row.before}</span>
				<span aria-hidden="true" class="px-1 text-muted-foreground">→</span>
				<span class="sr-only">changes to</span>
			{/if}
			<span>{row.after}</span>
		</p>
	{/each}
	<div class="flex flex-wrap items-center gap-2">
		<span class="text-muted-foreground">Colors:</span>
		{#if proposed.colors}
			<TerminalSwatches colors={proposed.colors} />
		{:else}
			<span>Verstehen theme</span>
		{/if}
		{#if !sameColors(current.colors, proposed.colors)}
			<span class="text-xs text-muted-foreground">
				(now {current.colors ? 'custom' : 'the Verstehen theme'})
			</span>
		{/if}
	</div>
</div>
