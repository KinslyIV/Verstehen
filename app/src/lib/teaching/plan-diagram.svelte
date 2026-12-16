<script lang="ts">
	import { on } from 'svelte/events';
	import { Expand, Maximize, Minus, Plus } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import ZoomDialog from '#lib/components/zoom-dialog.svelte';
	import PlanDiagram from './plan-diagram.svelte';
	import type { NodeStatus, Plan } from './plan.js';
	import {
		ARROW_HEAD,
		GRAPH_PAD,
		GLOW_BLUR,
		GLOW_MARGIN,
		GLOW_REACH,
		HEAD_H,
		HEAD_W,
		LINE_H,
		STROKE_W,
		TEXT_CAP_SCALE,
		layoutPlan
	} from './plan-layout.js';

	let {
		plan,
		statuses,
		linked,
		onfollow,
		expanded = false
	}: {
		plan: Plan;
		statuses?: Map<string, NodeStatus>;
		/** Live Plan only: nodes that link to the teaching they came from. */
		linked?: ReadonlySet<string>;
		onfollow?: (nodeId: string) => void;
		expanded?: boolean;
	} = $props();
	const markerId = $props.id();
	const layout = $derived(layoutPlan(plan));
	const pad = $derived(statuses ? GLOW_REACH : GRAPH_PAD);
	const width = $derived(layout.w + 2 * pad);
	const height = $derived(layout.h + 2 * pad);
	let viewport = $state<HTMLDivElement>();
	let viewportWidth = $state(0);
	let viewportHeight = $state(0);
	let adjusted = $state<{ x: number; y: number; zoom: number }>();
	let drag = $state<{
		pointerId: number;
		px: number;
		py: number;
		x: number;
		y: number;
		link: Element | null;
		moved: boolean;
	}>();
	let draggedLink: Element | null = null;
	let zoom = $state<ZoomDialog>();
	const titles = $derived(new Map(plan.nodes.map((node) => [node.id, node.title])));
	const links = $derived(onfollow ? linked : undefined);
	const floor = $derived(
		Math.max(0.02, Math.min(1.5, (viewportWidth - 16) / width, (viewportHeight - 16) / height))
	);
	const fitted = $derived({
		x: (viewportWidth - width * floor) / 2,
		y: (viewportHeight - height * floor) / 2,
		zoom: floor
	});
	const view = $derived(adjusted && adjusted.zoom > floor ? adjusted : fitted);

	function zoomBy(factor: number, x = viewportWidth / 2, y = viewportHeight / 2) {
		const zoom = Math.min(4, view.zoom * factor);
		if (zoom <= floor) {
			adjusted = undefined;
			return;
		}
		const scale = zoom / view.zoom;
		adjusted = { zoom, x: x - (x - view.x) * scale, y: y - (y - view.y) * scale };
	}

	$effect(() => {
		const element = viewport;
		if (!element) return;
		return on(
			element,
			'wheel',
			(event) => {
				event.preventDefault();
				const rect = element.getBoundingClientRect();
				const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
				zoomBy(Math.exp(-delta * 0.0015), event.clientX - rect.left, event.clientY - rect.top);
			},
			{ passive: false }
		);
	});

	function startDrag(event: PointerEvent & { currentTarget: HTMLDivElement }) {
		if (event.button !== 0) return;
		draggedLink = null;
		const link = (event.target as Element).closest('[data-plan-link]');
		if (view.zoom <= floor && !link) return;
		(link ?? event.currentTarget).setPointerCapture(event.pointerId);
		const { pointerId, clientX: px, clientY: py } = event;
		drag = { pointerId, px, py, x: view.x, y: view.y, link, moved: false };
	}

	function moveDrag(event: PointerEvent) {
		if (!drag || drag.pointerId !== event.pointerId) return;
		const dx = event.clientX - drag.px;
		const dy = event.clientY - drag.py;
		if (drag.link && !drag.moved && dx === 0 && dy === 0) return;
		drag.moved = true;
		if (view.zoom > floor) adjusted = { zoom: view.zoom, x: drag.x + dx, y: drag.y + dy };
	}

	function endDrag(event: PointerEvent) {
		if (drag?.pointerId === event.pointerId && drag.moved) draggedLink = drag.link;
	}

	/** A click that ends a drag from a node pans; keyboard activation has no click count. */
	function clickNode(event: MouseEvent & { currentTarget: Element }, id: string) {
		if (event.detail !== 0 && draggedLink === event.currentTarget) {
			draggedLink = null;
			return;
		}
		follow(id);
	}

	function keyNode(event: KeyboardEvent, id: string) {
		if (event.key !== 'Enter' && event.key !== ' ') return;
		event.preventDefault();
		follow(id);
	}

	function follow(id: string) {
		zoom?.close();
		onfollow?.(id);
	}
</script>

{#snippet diagram(interactive: boolean)}
	<svg
		role={links ? 'group' : 'img'}
		aria-label="Plan diagram"
		viewBox={`${layout.x - pad} ${layout.y - pad} ${width} ${height}`}
		class="mx-auto block h-auto"
		width={interactive ? width : undefined}
		style:max-width={interactive ? undefined : `${width * TEXT_CAP_SCALE}px`}
	>
		<defs>
			{#each [false, true] as dim (dim)}
				<marker
					id={dim ? markerId + '-dim' : markerId}
					viewBox="0 0 50.2 104"
					refX="27.2"
					refY="52"
					markerWidth={HEAD_W}
					markerHeight={HEAD_H}
					markerUnits="userSpaceOnUse"
					orient="auto"
				>
					<path d={ARROW_HEAD} class={dim ? 'fill-muted-foreground/45' : 'fill-foreground'} />
				</marker>
			{/each}
			<filter id={markerId + '-glow'} x="-60%" y="-60%" width="220%" height="220%">
				<feGaussianBlur stdDeviation={GLOW_BLUR} />
			</filter>
		</defs>
		{#each layout.paths as { path, from, to } (JSON.stringify([from, to]))}
			{@const dim =
				statuses && (statuses.get(from) === 'upcoming' || statuses.get(to) === 'upcoming')}
			<path
				d={path}
				class={dim ? 'fill-none stroke-muted-foreground/45' : 'fill-none stroke-foreground'}
				stroke-width={STROKE_W}
				marker-end={`url(#${markerId}${dim ? '-dim' : ''})`}
			/>
		{/each}
		{#snippet node(
			id: string,
			x: number,
			y: number,
			w: number,
			h: number,
			lines: string[],
			status: NodeStatus | undefined,
			link: boolean
		)}
			<g transform={`translate(${x}, ${y})`} data-testid={`plan-node-${id}`} data-status={status}>
				<rect
					width={w}
					height={h}
					class={[
						!statuses
							? 'fill-card stroke-foreground'
							: status === 'upcoming'
								? 'fill-card stroke-muted-foreground/45'
								: 'fill-background/50 stroke-foreground',
						link &&
							'transition-colors group-hover/plan-node:fill-accent group-focus-visible/plan-node:stroke-ring group-focus-visible/plan-node:stroke-2'
					]}
					stroke-width={STROKE_W}
				/>
				{#if statuses && status === 'current'}
					<rect
						data-testid="plan-current-glow"
						x={-GLOW_MARGIN}
						y={-GLOW_MARGIN}
						width={w + 2 * GLOW_MARGIN}
						height={h + 2 * GLOW_MARGIN}
						class="fill-yellow-400/25"
						filter={`url(#${markerId}-glow)`}
					/>
				{/if}
				{#each lines as line, index (index)}
					<text
						x={w / 2}
						y={(h - lines.length * LINE_H) / 2 + 10 + index * LINE_H}
						text-anchor="middle"
						class={statuses && status === 'upcoming'
							? 'fill-muted-foreground text-[11px]'
							: 'fill-foreground text-[11px]'}
					>
						{line}
					</text>
				{/each}
			</g>
		{/snippet}
		{#each layout.nodes as { id, x, y, w, h, lines, status: snapshotStatus } (id)}
			{@const status = statuses?.get(id) ?? snapshotStatus}
			{#if links?.has(id)}
				<g
					role="button"
					tabindex="0"
					aria-label={`${titles.get(id)}: Go to teaching step`}
					data-plan-link={id}
					class="group/plan-node cursor-pointer outline-none"
					onclick={(event) => clickNode(event, id)}
					onkeydown={(event) => keyNode(event, id)}
				>
					{@render node(id, x, y, w, h, lines, status, true)}
				</g>
			{:else}
				{@render node(id, x, y, w, h, lines, status, false)}
			{/if}
		{/each}
	</svg>
{/snippet}

{#if statuses}
	<div class="relative flex min-h-0 flex-1 flex-col">
		<div
			role="region"
			aria-label="Plan viewport. Drag to pan, scroll to zoom."
			bind:this={viewport}
			bind:clientWidth={viewportWidth}
			bind:clientHeight={viewportHeight}
			class="relative min-h-0 flex-1 touch-none overflow-hidden select-none"
			class:cursor-grab={view.zoom > floor && !drag}
			class:cursor-grabbing={!!drag && view.zoom > floor}
			onpointerdown={startDrag}
			onpointermove={moveDrag}
			onpointerup={endDrag}
			onlostpointercapture={() => (drag = undefined)}
		>
			<div
				data-testid="plan-view"
				data-zoom={view.zoom}
				class="absolute top-0 left-0 origin-top-left motion-safe:transition-transform motion-safe:duration-150"
				class:transition-none={!!drag || !adjusted}
				style:transform={`translate(${view.x}px, ${view.y}px) scale(${view.zoom})`}
			>
				{@render diagram(true)}
			</div>
		</div>
		<div class="flex justify-end gap-1 border-t p-2">
			<Button
				variant="ghost"
				size="icon-sm"
				aria-label="Zoom out"
				title="Zoom out"
				onclick={() => zoomBy(1 / 1.25)}
			>
				<Minus />
			</Button>
			<Button
				variant="ghost"
				size="icon-sm"
				aria-label="Fit plan to screen"
				title="Fit plan to screen"
				onclick={() => (adjusted = undefined)}
			>
				<Maximize />
			</Button>
			<Button
				variant="ghost"
				size="icon-sm"
				aria-label="Zoom in"
				title="Zoom in"
				onclick={() => zoomBy(1.25)}
			>
				<Plus />
			</Button>
			{#if !expanded}
				<Button
					variant="ghost"
					size="icon-sm"
					aria-label="Expand plan"
					title="Expand plan"
					onclick={() => zoom?.show()}
				>
					<Expand />
				</Button>
			{/if}
		</div>
	</div>
	{#if !expanded}
		<ZoomDialog bind:this={zoom} label="Plan, enlarged">
			<div
				class="flex size-full flex-col bg-background text-foreground"
				data-testid="plan-expanded"
			>
				<PlanDiagram {plan} {statuses} {linked} onfollow={onfollow && follow} expanded />
			</div>
		</ZoomDialog>
	{/if}
{:else}
	{@render diagram(false)}
{/if}
