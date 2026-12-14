<script lang="ts">
	import { useMessageScroller } from '#lib/components/ui/message-scroller/index.js';
	import ToolContent from '#lib/questions/tool-content.svelte';
	import { cn } from '#lib/utils.js';
	let {
		statement,
		entryId,
		focused = false
	}: { statement: string; entryId?: string; focused?: boolean } = $props();
	const { scrollToMessage } = useMessageScroller();
	$effect(() => {
		const id = entryId;
		if (!focused || !id) return;
		const frame = requestAnimationFrame(() => scrollToMessage(id, { align: 'center' }));
		return () => cancelAnimationFrame(frame);
	});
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
