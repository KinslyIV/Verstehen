<script lang="ts">
	import ToolContent from '#lib/questions/tool-content.svelte';
	import { cn } from '#lib/utils.js';
	let {
		statement,
		entryId,
		focused = false
	}: { statement: string; entryId?: string; focused?: boolean } = $props();
</script>

<div
	data-testid="problem-card"
	data-problem-entry-id={entryId}
	data-focused={focused || undefined}
	class={cn(
		'rounded-xl border bg-card p-4 text-sm text-card-foreground transition-shadow',
		focused && 'ring-2 ring-primary/60'
	)}
>
	<div class="mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">Problem</div>
	<div data-source-entry-id={entryId}><ToolContent content={statement} /></div>
</div>
