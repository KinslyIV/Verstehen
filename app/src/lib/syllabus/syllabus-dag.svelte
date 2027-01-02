<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import type { SyllabusBlockView } from '#lib/api/client.js';
	import { PanZoom } from '#lib/components/pan-zoom.svelte.js';
	import ZoomControls from '#lib/components/zoom-controls.svelte';
	import { renderMermaid, renderMermaidNow } from '#lib/markdown/mermaid-render.js';
	import { buildSyllabusMermaid, STATUS_META } from './syllabus.js';

	let {
		blocks,
		selectedId,
		onselect
	}: {
		blocks: readonly SyllabusBlockView[];
		selectedId?: string;
		onselect: (blockId: string) => void;
	} = $props();

	const built = $derived(buildSyllabusMermaid(blocks));
	const byId = $derived(new Map(blocks.map((block) => [block.id, block])));
	let svg = $state<string | null>(null);
	let failure = $state<string | null>(null);
	let diagramWidth = $state(0);
	let diagramHeight = $state(0);
	const panZoom = new PanZoom(() => ({ width: diagramWidth || 400, height: diagramHeight || 200 }));
	let dragNode: Element | null = null;
	let draggedNode: Element | null = null;

	$effect(() => {
		const chart = built.chart;
		try {
			const now = renderMermaidNow(chart);
			if (now !== null) {
				svg = now;
				failure = null;
				return;
			}
		} catch (cause) {
			failure = cause instanceof Error ? cause.message : String(cause);
			return;
		}
		const controller = new AbortController();
		renderMermaid(chart, controller.signal)
			.then((rendered) => {
				if (controller.signal.aborted) return;
				svg = rendered;
				failure = null;
			})
			.catch((cause) => {
				if (!controller.signal.aborted) {
					failure = cause instanceof Error ? cause.message : String(cause);
				}
			});
		return () => controller.abort(ABORTED);
	});

	/** Annotates rendered pele SVG nodes with status, optional, selected, and click metadata. */
	function decorate(container: HTMLElement) {
		const apply = () => {
			for (const node of container.querySelectorAll<SVGGElement>('.pele-node')) {
				const rawId = node.getAttribute('data-id');
				if (!rawId) continue;
				const blockId = built.nodeIdToBlockId.get(rawId);
				if (!blockId) continue;
				const block = byId.get(blockId);
				if (!block) continue;
				node.dataset.blockId = blockId;
				node.dataset.status = block.status;
				node.dataset.optional = String(block.optional);
				node.dataset.selected = String(selectedId === blockId);
				node.dataset.testid = `syllabus-dag-node-${blockId}`;
				node.setAttribute('role', 'button');
				node.setAttribute('tabindex', '0');
				node.setAttribute(
					'aria-label',
					`${block.title}, ${STATUS_META[block.status].label}${block.optional ? ', optional' : ''}`
				);
				node.setAttribute('aria-pressed', String(selectedId === blockId));
			}
		};
		apply();
	}

	function startDrag(event: PointerEvent & { currentTarget: HTMLDivElement }) {
		if (event.button !== 0) return;
		draggedNode = null;
		dragNode = (event.target as Element).closest('[data-block-id]');
		if (!panZoom.zoomed && !dragNode) return;
		panZoom.startPan(event, dragNode ?? event.currentTarget);
	}

	function endDrag(event: PointerEvent) {
		if (panZoom.endPan(event)) draggedNode = dragNode;
	}

	function handleClick(event: MouseEvent) {
		const target = (event.target as Element | null)?.closest<SVGGElement>('[data-block-id]');
		if (!target) return;
		if (event.detail !== 0 && draggedNode === target) {
			draggedNode = null;
			return;
		}
		const blockId = target.dataset.blockId;
		if (blockId) onselect(blockId);
	}

	function handleKeydown(event: KeyboardEvent) {
		if (event.key !== 'Enter' && event.key !== ' ') return;
		const target = (event.target as Element | null)?.closest<SVGGElement>('[data-block-id]');
		if (!target?.dataset.blockId) return;
		event.preventDefault();
		onselect(target.dataset.blockId);
	}
</script>

<div class="relative flex h-full min-h-80 flex-col bg-background" data-testid="syllabus-dag">
	{#if failure}
		<div role="alert" class="p-6 text-sm text-destructive">
			Could not render diagram: {failure}
		</div>
	{:else if svg === null}
		<div
			aria-busy="true"
			class="flex flex-1 items-center justify-center p-6 text-sm text-muted-foreground"
		>
			Rendering syllabus graph…
		</div>
	{:else}
		<div
			role="region"
			aria-label="Syllabus graph viewport. Drag to pan, scroll to zoom."
			data-testid="syllabus-dag-viewport"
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
			<!-- svelte-ignore a11y_no_static_element_interactions -->
			<div
				data-testid="syllabus-dag-view"
				data-zoom={panZoom.view.zoom}
				bind:clientWidth={diagramWidth}
				bind:clientHeight={diagramHeight}
				class="syllabus-diagram absolute top-0 left-0 origin-top-left motion-safe:transition-transform motion-safe:duration-150"
				class:transition-none={!!panZoom.pan || !panZoom.adjusted}
				style:transform={panZoom.transform}
				onclick={handleClick}
				onkeydown={handleKeydown}
				{@attach (el) => {
					void svg;
					void blocks;
					void selectedId;
					decorate(el);
				}}
			>
				<!-- eslint-disable-next-line svelte/no-at-html-tags -->
				{@html svg}
			</div>
		</div>
		<div
			class="absolute bottom-3 left-3 flex flex-wrap items-center gap-3 rounded-lg border bg-background/90 px-2.5 py-1.5 text-[11px] text-muted-foreground shadow-sm"
		>
			<span>○ Not started</span>
			<span>◐ In progress</span>
			<span>✓ Done</span>
			<span>⊘ Skipped</span>
			<span class="border-l pl-2.5">--- Optional</span>
		</div>
		<div
			class="absolute right-3 bottom-3 flex gap-1 rounded-lg border bg-background/90 p-1 shadow-sm"
		>
			<ZoomControls {panZoom} label="syllabus graph" />
		</div>
	{/if}
</div>

<style>
	.syllabus-diagram {
		--pele-bg: var(--background);
		--pele-fg: var(--foreground);
		--pele-muted: var(--muted-foreground);
		--pele-line: var(--muted-foreground);
		--pele-surface: var(--card);
		--pele-surface-alt: var(--secondary);
		--pele-border: var(--border);
		--pele-radius: 8px;
	}
	.syllabus-diagram :global(svg) {
		display: block;
		max-width: none;
		height: auto;
	}
	.syllabus-diagram :global(.pele-node) {
		cursor: pointer;
		outline: none;
	}
	.syllabus-diagram :global(.pele-node rect) {
		transition:
			stroke 120ms ease,
			fill 120ms ease,
			stroke-width 120ms ease;
	}
	.syllabus-diagram :global(.pele-node:hover rect) {
		stroke: var(--foreground);
	}
	.syllabus-diagram :global(.pele-node:focus-visible rect) {
		stroke: var(--ring);
		stroke-width: 2.5px;
	}
	.syllabus-diagram :global(.pele-node[data-optional='true'] rect) {
		stroke-dasharray: 5 4;
	}
	.syllabus-diagram :global(.pele-node[data-status='done'] rect) {
		fill: color-mix(in srgb, #10b981 14%, var(--card));
		stroke: color-mix(in srgb, #10b981 65%, var(--border));
	}
	.syllabus-diagram :global(.pele-node[data-status='in_progress'] rect) {
		fill: color-mix(in srgb, #0ea5e9 14%, var(--card));
		stroke: color-mix(in srgb, #0ea5e9 65%, var(--border));
	}
	.syllabus-diagram :global(.pele-node[data-status='skipped']) {
		opacity: 0.65;
	}
	.syllabus-diagram :global(.pele-node[data-status='skipped'] rect) {
		stroke-dasharray: 4 3;
	}
	.syllabus-diagram :global(.pele-node[data-selected='true'] rect) {
		stroke: var(--primary);
		stroke-width: 2.5px;
	}
</style>
