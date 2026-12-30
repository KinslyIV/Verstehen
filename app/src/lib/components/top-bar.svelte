<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Pin, PinOff } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { EDGE_PX, topBar } from '#lib/layout/top-bar.svelte.js';
	import { cn } from '#lib/utils.js';

	let {
		class: className,
		pin = false,
		notices,
		children
	}: { class?: string; pin?: boolean; notices?: Snippet; children: Snippet } = $props();
	let bar = $state<HTMLElement>();
	let root = $state<HTMLElement>();
	let noticesHeight = $state(0);
	const atEdge = {};
	const overBar = {};

	$effect(() => (bar ? topBar.attach(bar) : undefined));

	/** The edge is found from coordinates, so the content under it still gets every pointer event. */
	function trackEdge(event: PointerEvent) {
		if (!topBar.hides || !root) return;
		const { left, right } = root.getBoundingClientRect();
		const inside = event.clientX >= left && event.clientX < right;
		topBar.pointerOver(atEdge, event.buttons === 0 && event.clientY <= EDGE_PX && inside);
	}
</script>

<svelte:window
	onpointermovecapture={trackEdge}
	onpointerdowncapture={() => topBar.pointerOver(atEdge, false)}
	onpointerleavecapture={(event) =>
		event.relatedTarget === null && topBar.pointerOver(atEdge, false)}
/>

<!-- Hidden, the bar floats over the content from a zero-height slot, so showing it resizes nothing. -->
<div
	bind:this={root}
	role="presentation"
	class="shrink-0"
	style:--notices-height="{noticesHeight}px"
	onpointermove={() => topBar.pointerOver(overBar, topBar.revealed)}
	onpointerleave={() => topBar.pointerOver(overBar, false)}
>
	<div
		role="presentation"
		class={topBar.hides ? 'relative z-30 h-0' : undefined}
		onfocusin={() => topBar.hides && topBar.focusIn()}
		onfocusout={() => topBar.hides && topBar.settle()}
	>
		<header
			bind:this={bar}
			data-testid="top-bar"
			data-hidden={topBar.hides && !topBar.revealed ? '' : undefined}
			class={cn(
				'@container flex items-center gap-1 border-b',
				topBar.compact ? 'h-9' : 'h-[calc(3rem+var(--safe-top))] pt-(--safe-top)',
				topBar.hides &&
					'absolute inset-x-0 top-0 bg-background transition-transform duration-150 motion-reduce:transition-none',
				topBar.hides && (topBar.revealed ? 'translate-y-(--notices-height)' : '-translate-y-full'),
				className
			)}
		>
			{@render children()}
			{#if pin && topBar.compact}
				<Button
					variant="ghost"
					size="icon-sm"
					aria-label="Pin top bar"
					title={topBar.autoHide
						? 'Keep the top bar visible'
						: 'Hide the top bar until the pointer reaches the top edge'}
					aria-pressed={!topBar.autoHide}
					data-testid="top-bar-pin"
					class="text-muted-foreground hover:text-foreground @max-sm:hidden"
					onclick={() => topBar.set(!topBar.autoHide)}
				>
					{#if topBar.autoHide}<PinOff class="size-4" />{:else}<Pin class="size-4" />{/if}
				</Button>
			{/if}
		</header>
	</div>
	<div bind:clientHeight={noticesHeight}>{@render notices?.()}</div>
</div>
