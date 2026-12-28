<script lang="ts">
	import { areaBetween, isTinyArea, type AreaRect, type Point } from './pdf-area.js';

	let {
		area,
		class: className = '',
		onstart,
		ondraw
	}: {
		area?: AreaRect;
		class?: string;
		onstart: () => void;
		ondraw: (area: AreaRect) => void;
	} = $props();

	let drag: { pointer: number; from: Point } | undefined;
	let draft = $state.raw<AreaRect>();
	const shown = $derived(draft ?? area);

	function locate(event: PointerEvent) {
		const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
		return { point: { x: event.clientX - box.left, y: event.clientY - box.top }, size: box };
	}

	function press(event: PointerEvent) {
		if (event.button !== 0 || !event.isPrimary) return;
		event.preventDefault();
		window.getSelection()?.removeAllRanges();
		(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
		drag = { pointer: event.pointerId, from: locate(event).point };
		onstart();
	}

	function move(event: PointerEvent) {
		if (drag?.pointer !== event.pointerId) return;
		const { point, size } = locate(event);
		draft = areaBetween(drag.from, point, size);
	}

	function release(event: PointerEvent) {
		if (drag?.pointer !== event.pointerId) return;
		const { point, size } = locate(event);
		const drawn = areaBetween(drag.from, point, size);
		cancel();
		if (!isTinyArea(drawn, size)) ondraw(drawn);
	}

	function cancel() {
		drag = undefined;
		draft = undefined;
	}
</script>

<div
	role="presentation"
	class="relative z-10 cursor-crosshair touch-none {className}"
	data-testid="pdf-area-surface"
	onpointerdown={press}
	onpointermove={move}
	onpointerup={release}
	onpointercancel={cancel}
>
	{#if shown}
		<div
			class="pointer-events-none absolute border-2 border-blue-600 bg-blue-500/15"
			data-testid="pdf-area"
			style:left="{shown.x * 100}%"
			style:top="{shown.y * 100}%"
			style:width="{shown.width * 100}%"
			style:height="{shown.height * 100}%"
		></div>
	{/if}
</div>
