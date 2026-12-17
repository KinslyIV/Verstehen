<script lang="ts">
	import { TabletSmartphone } from '@lucide/svelte';
	import { cn } from '#lib/utils.js';
	import { drawingPad } from './drawing-pad-link.svelte.js';
	import type { DrawingPadItem } from './types.js';

	let {
		item,
		class: className
	}: { item: () => DrawingPadItem | Promise<DrawingPadItem>; class?: string } = $props();
	const FEEDBACK_MS = 4000;
	let sending = $state(false);
	let feedback = $state<string | null>(null);

	async function send() {
		sending = true;
		feedback = null;
		try {
			const pads = await drawingPad.send(await item());
			feedback = pads ? 'Sent to pad' : 'Open Drawing Pad on your tablet first';
		} catch (cause) {
			feedback = cause instanceof Error ? cause.message : String(cause);
		} finally {
			sending = false;
		}
	}

	$effect(() => {
		if (!feedback) return;
		const timer = setTimeout(() => (feedback = null), FEEDBACK_MS);
		return () => clearTimeout(timer);
	});
</script>

{#if drawingPad.available}
	<span
		class={cn('inline-flex items-center gap-1.5 text-muted-foreground', className)}
		data-testid="send-to-pad"
	>
		<span role="status" class="text-xs">{feedback}</span>
		<button
			type="button"
			aria-label="Send to Drawing Pad"
			title="Send to Drawing Pad"
			disabled={sending}
			onclick={send}
			class="rounded-md p-1.5 hover:bg-accent hover:text-foreground disabled:opacity-50"
		>
			<TabletSmartphone class="size-3.5" />
		</button>
	</span>
{/if}
