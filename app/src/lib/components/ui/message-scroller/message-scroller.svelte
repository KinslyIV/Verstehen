<script lang="ts">
	import { MessageScroller as MessageScrollerPrimitive } from '@shadcn-svelte/primitives/message-scroller';
	import { cn } from '#lib/utils.js';

	let {
		class: className,
		ref = $bindable(null),
		...restProps
	}: MessageScrollerPrimitive.RootProps = $props();
</script>

<MessageScrollerPrimitive.Root
	bind:ref
	data-slot="message-scroller"
	class={cn(
		'group/message-scroller relative flex size-full min-h-0 flex-col overflow-hidden',
		// A painted fade: a mask-image on the scroller costs window-sized GPU buffers.
		'after:pointer-events-none after:absolute after:inset-x-0 after:bottom-0 after:h-10 after:bg-linear-to-t after:from-background after:opacity-0 after:transition-opacity data-[scrollable~=end]:after:opacity-100',
		className
	)}
	{...restProps}
/>
