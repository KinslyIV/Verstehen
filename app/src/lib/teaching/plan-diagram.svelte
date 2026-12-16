<script lang="ts">
	import { Expand } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import ZoomDialog from '#lib/components/zoom-dialog.svelte';
	import { PanZoom } from '#lib/components/pan-zoom.svelte.js';
	import ZoomControls from '#lib/components/zoom-controls.svelte';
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
	const panZoom = new PanZoom(() => ({ width, height }));
	let dragLink: Element | null = null;
	let draggedLink: Element | null = null;
	let zoom = $state<ZoomDialog>();
	const titles = $derived(new Map(plan.nodes.map((node) => [node.id, node.title])));
	const links = $derived(onfollow ? linked : undefined);

	function startDrag(event: PointerEvent & { currentTarget: HTMLDivElement }) {
		if (event.button !== 0) return;
		draggedLink = null;
		dragLink = (event.target as Element).closest('[data-plan-link]');
		if (!panZoom.zoomed && !dragLink) return;
		panZoom.startPan(event, dragLink ?? event.currentTarget);
	}

	function endDrag(event: PointerEvent) {
		if (panZoom.endPan(event)) draggedLink = dragLink;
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
			data-testid="plan-viewport"
			{@attach panZoom.wheel}
			bind:clientWidth={panZoom.viewportWidth}
			bind:clientHeight={panZoom.viewportHeight}
			class="relative min-h-0 flex-1 touch-none overflow-hidden select-none"
			class:cursor-grab={panZoom.zoomed && !panZoom.pan}
			class:cursor-grabbing={!!panZoom.pan && panZoom.zoomed}
			onpointerdown={startDrag}
			onpointermove={(event) => panZoom.movePan(event)}
			onpointerup={endDrag}
			onlostpointercapture={() => (panZoom.pan = undefined)}
		>
			<div
				data-testid="plan-view"
				data-zoom={panZoom.view.zoom}
				class="absolute top-0 left-0 origin-top-left motion-safe:transition-transform motion-safe:duration-150"
				class:transition-none={!!panZoom.pan || !panZoom.adjusted}
				style:transform={panZoom.transform}
			>
				{@render diagram(true)}
			</div>
		</div>
		<div
			class={expanded
				? 'absolute right-3 bottom-3 flex gap-1 rounded-lg border bg-background/90 p-1 shadow-sm'
				: 'flex justify-end gap-1 border-t p-2'}
		>
			<ZoomControls {panZoom} label="plan" />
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
