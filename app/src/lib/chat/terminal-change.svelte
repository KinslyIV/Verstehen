<script lang="ts">
	import TerminalSwatches from '#lib/code/terminal-swatches.svelte';
	import { terminalFontText, type Preview } from './settings-proposal.js';

	let { preview }: { preview: Extract<Preview, { kind: 'terminal_appearance' }> } = $props();
	const { current, proposed } = $derived(preview);
	const onOff = (on: boolean | undefined) => (on ? 'On' : 'Off');
	const selectedText = $derived(current.colors?.selection_foreground ?? null);
	const newSelectedText = $derived(proposed.colors?.selection_foreground ?? null);
	const rows = $derived(
		[
			'font_family' in proposed && {
				label: 'Font',
				before: terminalFontText(current.font_family ?? null),
				after: terminalFontText(proposed.font_family ?? null)
			},
			'font_size' in proposed && {
				label: 'Size',
				before: `${current.font_size} px`,
				after: `${proposed.font_size} px`
			},
			'bold_weight' in proposed && {
				label: 'Bold weight',
				before: String(current.bold_weight),
				after: String(proposed.bold_weight)
			},
			'bright_bold' in proposed && {
				label: 'Bright colors for bold text',
				before: onOff(current.bright_bold),
				after: onOff(proposed.bright_bold)
			},
			'ligatures' in proposed && {
				label: 'Ligatures',
				before: onOff(current.ligatures),
				after: onOff(proposed.ligatures)
			},
			'colors' in proposed &&
				selectedText !== newSelectedText && {
					label: 'Selected text',
					before: selectedText ?? 'keeps its colors',
					after: newSelectedText ?? 'keeps its colors'
				}
		].filter((row) => row !== false)
	);
</script>

<div data-testid="settings-proposal-terminal" class="space-y-1">
	{#each rows as row (row.label)}
		<p class="wrap-anywhere">
			<span class="text-muted-foreground">{row.label}:</span>
			<span class="text-muted-foreground">{row.before}</span>
			<span aria-hidden="true" class="px-1 text-muted-foreground">→</span>
			<span class="sr-only">changes to</span>
			<span>{row.after}</span>
		</p>
	{/each}
	{#if 'colors' in proposed}
		<div class="flex flex-wrap items-center gap-2">
			<span class="text-muted-foreground">Colors:</span>
			{#if proposed.colors}
				<TerminalSwatches colors={proposed.colors} />
			{:else}
				<span>Verstehen theme</span>
			{/if}
			<span class="text-xs text-muted-foreground">
				(now {current.colors ? 'custom' : 'the Verstehen theme'})
			</span>
		</div>
	{/if}
</div>
