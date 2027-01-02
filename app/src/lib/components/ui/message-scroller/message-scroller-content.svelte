<script lang="ts">
	import { MessageScroller as MessageScrollerPrimitive } from '@shadcn-svelte/primitives/message-scroller';
	import { cn } from '#lib/utils.js';

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: MessageScrollerPrimitive.ContentProps = $props();
</script>

<!-- The viewport recolors its scrollbar on every autoscroll; `scrollbar-color` inherits, so without
     this reset each toggle restyles every row. -->
<MessageScrollerPrimitive.Content
	bind:ref
	data-slot="message-scroller-content"
	class={cn('flex h-max min-h-full [scrollbar-color:auto] flex-col gap-8', className)}
	{...restProps}
/>
