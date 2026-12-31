<script lang="ts">
	import { untrack, type Snippet } from 'svelte';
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
	let hovered: HTMLIFrameElement | undefined;
	let frameEdge = $state.raw<{ left: number; width: number }>();
	const sizes = new ResizeObserver(() => hovered && measureFrame());
	const atEdge = {};
	const overBar = {};
	const overFrameStrip = {};

	$effect(() => (bar ? topBar.attach(bar) : undefined));
	$effect(() => {
		if (!topBar.hides) untrack(forgetFrame);
	});
	$effect(() => () => {
		sizes.disconnect();
		[atEdge, overBar, overFrameStrip].forEach((key) => topBar.pointerOver(key, false));
	});

	const columnHolds = (left: number) => {
		const box = root?.getBoundingClientRect();
		return box !== undefined && left >= box.left && left < box.right;
	};

	/** The edge is found from coordinates, so the content under it still gets every pointer event. */
	function trackEdge(event: PointerEvent) {
		if (!topBar.hides) return;
		if (event.buttons !== 0 || event.clientY > EDGE_PX) return topBar.pointerOver(atEdge, false);
		topBar.pointerOver(atEdge, columnHolds(event.clientX));
	}

	/** The frame under the pointer gets the moves instead of the page, so its top edge gets a strip of ours. */
	function trackFrame(event: PointerEvent) {
		if (!topBar.hides) return;
		const target = event.target;
		if (target instanceof HTMLIFrameElement && event.buttons === 0) {
			if (hovered !== target) watchSize(target);
			hovered = target;
			measureFrame();
		} else if (!(target instanceof HTMLElement && target.dataset.testid === 'top-bar-frame-edge')) {
			forgetFrame();
		}
	}

	/** Reads the hovered frame again, as it moves under a still pointer when its pane scrolls or resizes. */
	function measureFrame() {
		const box = hovered?.getBoundingClientRect();
		if (
			!box ||
			!hovered?.isConnected ||
			box.top > EDGE_PX ||
			box.bottom <= 0 ||
			!columnHolds(box.left)
		)
			frameEdge = undefined;
		else frameEdge = { left: box.left, width: box.width };
		if (!frameEdge) topBar.pointerOver(overFrameStrip, false);
	}

	function watchSize(frame: HTMLIFrameElement) {
		sizes.disconnect();
		sizes.observe(frame);
		if (frame.parentElement) sizes.observe(frame.parentElement);
	}

	function forgetFrame() {
		sizes.disconnect();
		hovered = undefined;
		measureFrame();
	}

	function leftWindow(event: PointerEvent) {
		if (event.relatedTarget !== null) return;
		topBar.pointerOver(atEdge, false);
		forgetFrame();
	}
</script>

<svelte:document onscrollcapture={() => hovered && measureFrame()} />

<svelte:window
	onpointermovecapture={trackEdge}
	onpointerovercapture={trackFrame}
	onresize={() => hovered && measureFrame()}
	onpointerdowncapture={() => topBar.pointerOver(atEdge, false)}
	onpointerleavecapture={leftWindow}
/>

<!-- Hidden, the bar floats over the content from a zero-height slot, so showing it resizes nothing. -->
<div
	bind:this={root}
	role="presentation"
	class="flex shrink-0 flex-col"
	onpointermove={() => topBar.pointerOver(overBar, topBar.revealed)}
	onpointerleave={() => topBar.pointerOver(overBar, false)}
>
	<div
		role="presentation"
		class={topBar.hides ? 'relative z-30 h-0' : undefined}
		onfocusin={() => topBar.hides && topBar.focusIn()}
		onfocusout={() => topBar.hides && topBar.settle()}
	>
		<!-- The slide is clipped to the bar's own height, so it never paints over a notice above. -->
		<div
			class={topBar.hides
				? 'pointer-events-none absolute inset-x-0 top-0 h-9 overflow-hidden'
				: undefined}
		>
			<header
				bind:this={bar}
				data-testid="top-bar"
				data-hidden={topBar.hides && !topBar.revealed ? '' : undefined}
				class={cn(
					'@container flex items-center gap-1 border-b',
					topBar.compact ? 'h-9' : 'h-[calc(3rem+var(--safe-top))] pt-(--safe-top)',
					topBar.hides &&
						'pointer-events-auto bg-background transition-transform duration-150 motion-reduce:transition-none',
					topBar.hides && (topBar.revealed ? 'translate-y-0' : '-translate-y-full'),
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
						class="size-7 text-muted-foreground hover:text-foreground @max-sm:hidden"
						onclick={() => topBar.set(!topBar.autoHide)}
					>
						{#if topBar.autoHide}<PinOff class="size-4" />{:else}<Pin class="size-4" />{/if}
					</Button>
				{/if}
			</header>
		</div>
		{#if topBar.hides && frameEdge}
			<div
				data-testid="top-bar-frame-edge"
				role="presentation"
				class="fixed top-0"
				style:left="{frameEdge.left}px"
				style:width="{frameEdge.width}px"
				style:height="{EDGE_PX}px"
				onpointerenter={() => topBar.pointerOver(overFrameStrip, true)}
				onpointerleave={() => topBar.pointerOver(overFrameStrip, false)}
			></div>
		{/if}
	</div>
	<div class={topBar.hides ? 'order-first' : undefined}>{@render notices?.()}</div>
</div>
