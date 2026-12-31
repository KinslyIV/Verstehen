<script lang="ts">
	import { untrack } from 'svelte';
	import { EDGE_PX, type HidingEdge } from '#lib/layout/hiding-edge.svelte.js';

	let {
		edge,
		side,
		active,
		testid,
		holds = () => true,
		ignores = () => false
	}: {
		edge: HidingEdge;
		side: 'top' | 'left';
		active: boolean;
		testid: string;
		/** Whether a position along the edge counts, such as the column a top bar covers. */
		holds?: (along: number) => boolean;
		/** Pointer moves this edge leaves to something else, such as the floating sidebar. */
		ignores?: (event: PointerEvent) => boolean;
	} = $props();

	type Strip = { left: number; top: number; width: number; height: number };
	let hovered: HTMLIFrameElement | undefined;
	let strip = $state.raw<Strip>();
	const sizes = new ResizeObserver(() => hovered && measureFrame());
	const atEdge = {};
	const overFrameStrip = {};

	$effect(() => {
		if (!active)
			untrack(() => {
				forgetFrame();
				edge.dismiss();
			});
	});
	$effect(() => () => {
		sizes.disconnect();
		[atEdge, overFrameStrip].forEach((key) => edge.pointerOver(key, false));
	});

	/** The top row of the window belongs to the top edge, so the left edge starts below it. */
	const onEdge = (event: PointerEvent) =>
		side === 'top'
			? event.clientY <= EDGE_PX && holds(event.clientX)
			: event.clientX <= EDGE_PX && event.clientY > EDGE_PX;

	/** The edge is found from coordinates, so the content under it still gets every pointer event. */
	function trackEdge(event: PointerEvent) {
		if (!active) return;
		edge.pointerOver(atEdge, event.buttons === 0 && !ignores(event) && onEdge(event));
	}

	/** The frame under the pointer gets the moves instead of the page, so its edge gets a strip of ours. */
	function trackFrame(event: PointerEvent) {
		if (!active) return;
		const target = event.target;
		if (target instanceof HTMLIFrameElement && event.buttons === 0) {
			if (hovered !== target) watchSize(target);
			hovered = target;
			measureFrame();
		} else if (!(target instanceof HTMLElement && target.dataset.testid === testid)) {
			forgetFrame();
		}
	}

	function stripFor(box: DOMRect): Strip | undefined {
		if (side === 'top') {
			if (box.top > EDGE_PX || box.bottom <= 0 || !holds(box.left)) return undefined;
			return { left: box.left, top: 0, width: box.width, height: EDGE_PX };
		}
		const top = Math.max(box.top, EDGE_PX);
		const height = Math.min(box.bottom, window.innerHeight) - top;
		if (box.left > EDGE_PX || box.right <= 0 || height <= 0) return undefined;
		return { left: 0, top, width: EDGE_PX, height };
	}

	/** Reads the hovered frame again, as it moves under a still pointer when its pane scrolls or resizes. */
	function measureFrame() {
		const box = hovered?.getBoundingClientRect();
		strip = box && hovered?.isConnected ? stripFor(box) : undefined;
		if (!strip) edge.pointerOver(overFrameStrip, false);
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
		edge.pointerOver(atEdge, false);
		forgetFrame();
	}
</script>

<svelte:document onscrollcapture={() => hovered && measureFrame()} />

<svelte:window
	onpointermovecapture={trackEdge}
	onpointerovercapture={trackFrame}
	onresize={() => hovered && measureFrame()}
	onpointerdowncapture={() =>
		[atEdge, overFrameStrip].forEach((key) => edge.pointerOver(key, false))}
	onpointerleavecapture={leftWindow}
/>

{#if active && strip}
	<div
		data-testid={testid}
		role="presentation"
		class="fixed z-30"
		style:left="{strip.left}px"
		style:top="{strip.top}px"
		style:width="{strip.width}px"
		style:height="{strip.height}px"
		onpointerenter={(event) => edge.pointerOver(overFrameStrip, event.buttons === 0)}
		onpointerleave={() => edge.pointerOver(overFrameStrip, false)}
	></div>
{/if}
