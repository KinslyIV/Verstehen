<script lang="ts">
	import { MessageScroller as MessageScrollerPrimitive } from '@shadcn-svelte/primitives/message-scroller';
	import { getRowState } from './deferred.js';
	import { cn } from '#lib/utils.js';

	let {
		ref = $bindable(null),
		class: className,
		scrollAnchor = false,
		children,
		...restProps
	}: MessageScrollerPrimitive.ItemProps = $props();
	const row = getRowState();
</script>

<MessageScrollerPrimitive.Item
	bind:ref
	data-slot="message-scroller-item"
	{scrollAnchor}
	class={cn(
		'min-w-0 shrink-0',
		!row?.().eager && '[contain-intrinsic-size:auto_10rem] [content-visibility:auto]',
		className
	)}
	{...restProps}
>
	{#if !row?.().deferred}{@render children?.()}{/if}
</MessageScrollerPrimitive.Item>
