<script lang="ts">
	import type { TerminalColors } from './theme.js';

	let { colors }: { colors: TerminalColors } = $props();
</script>

<div
	role="img"
	data-testid="terminal-swatches"
	aria-label={`Terminal colors: background ${colors.background}, foreground ${colors.foreground}`}
	class="flex items-center gap-2"
>
	<span
		class="flex size-6 items-center justify-center rounded border font-mono text-[10px]"
		style:background-color={colors.background}
		style:color={colors.foreground}
	>
		Aa
	</span>
	<span class="flex gap-px">
		{#each colors.palette as color, index (index)}
			<span class="size-3.5 rounded-sm" style:background-color={color}></span>
		{/each}
	</span>
</div>
