<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import { getContext } from 'svelte';
	import { renderMermaid, renderMermaidNow } from './mermaid-render';
	import { streamingContextKey } from './streaming-context';
	import CopyButton from './copy-button.svelte';
	import ZoomDialog from '#lib/components/zoom-dialog.svelte';
	import { svgDataUri } from '#lib/jobs/jobs.js';
	import SendToPadButton from '#lib/plugins/send-to-pad-button.svelte';
	import { fencedMarkdown } from './block-text';
	import { PanZoom } from '#lib/components/pan-zoom.svelte.js';
	import ZoomControls from '#lib/components/zoom-controls.svelte';
	const STREAMING_RENDER_INTERVAL_MS = 250;
	let { source, meta = '' }: { source: string; meta?: string } = $props();
	const isStreaming = getContext<(() => boolean) | undefined>(streamingContextKey);
	const fence = $derived(fencedMarkdown('mermaid', meta, source));
	let attempt = $state(0);
	let zoom = $state<ZoomDialog>();
	let svg = $state<string | null>(null);
	let renderedSource = $state<string | null>(null);
	const zoomedSvg = $derived.by(() => {
		if (!svg || renderedSource === null) return svg;
		try {
			return renderMermaidNow(renderedSource) ?? svg;
		} catch {
			return svg;
		}
	});
	let failure = $state<{ source: string; message: string } | null>(null);
	let lastRenderAt = 0;
	let diagramWidth = $state(0);
	let diagramHeight = $state(0);
	const panZoom = new PanZoom(() => ({ width: diagramWidth, height: diagramHeight }));
	const failed = $derived(failure?.source === source && !isStreaming?.());
	$effect(() => {
		void attempt;
		const code = source;
		const streaming = isStreaming?.() ?? false;
		const fail = (reason: unknown) => {
			failure = {
				source: code,
				message: reason instanceof Error ? reason.message : String(reason)
			};
		};
		if (!streaming) {
			try {
				const now = renderMermaidNow(code);
				if (now !== null) {
					svg = now;
					renderedSource = code;
					failure = null;
					return;
				}
			} catch (reason) {
				fail(reason);
				return;
			}
		}
		const controller = new AbortController();
		const render = () => {
			lastRenderAt = performance.now();
			renderMermaid(code, controller.signal)
				.then((result) => {
					if (controller.signal.aborted) return;
					svg = result;
					renderedSource = code;
					failure = null;
				})
				.catch((reason) => {
					if (!controller.signal.aborted) fail(reason);
				});
		};
		const wait = streaming
			? Math.max(0, STREAMING_RENDER_INTERVAL_MS - (performance.now() - lastRenderAt))
			: 0;
		const timer = setTimeout(render, wait);
		return () => {
			clearTimeout(timer);
			controller.abort(ABORTED);
		};
	});
</script>

<div
	class="my-4 rounded-lg border border-border bg-background p-3"
	data-testid="md-mermaid"
	data-selection-markdown={fence}
>
	{#if svg === null && !failed}<div aria-busy="true" class="p-4 text-sm text-muted-foreground">
			Rendering diagram…
		</div>
	{:else if svg !== null && !failed}
		<div class="diagram overflow-auto">{@html svg}</div>
		<div class="flex justify-end gap-2">
			<SendToPadButton
				item={() => ({
					kind: 'mermaid',
					source,
					svgDataUrl: svgDataUri(svg!),
					label: 'Diagram'
				})}
			/><CopyButton text={fence} label="Copy diagram source" /><button
				type="button"
				class="text-xs text-muted-foreground"
				aria-label="Expand diagram"
				onclick={() => {
					panZoom.fit();
					zoom?.show();
				}}
			>
				Expand
			</button>
		</div>
		<ZoomDialog bind:this={zoom} label="Diagram, enlarged" wheel={panZoom.wheel}>
			<div class="relative size-full bg-background text-foreground" data-testid="md-mermaid-zoomed">
				<div
					role="region"
					aria-label="Diagram viewport. Drag to pan, scroll to zoom."
					bind:clientWidth={panZoom.viewportWidth}
					bind:clientHeight={panZoom.viewportHeight}
					class="relative size-full touch-none overflow-hidden select-none"
					class:cursor-grab={panZoom.zoomed && !panZoom.pan}
					class:cursor-grabbing={panZoom.zoomed && !!panZoom.pan}
					onpointerdown={(event) => {
						if (event.button === 0 && panZoom.zoomed) panZoom.startPan(event, event.currentTarget);
					}}
					onpointermove={(event) => panZoom.movePan(event)}
					onlostpointercapture={() => (panZoom.pan = undefined)}
				>
					<div
						data-testid="md-mermaid-view"
						data-zoom={panZoom.view.zoom}
						bind:clientWidth={diagramWidth}
						bind:clientHeight={diagramHeight}
						class="diagram zoomed absolute top-0 left-0 origin-top-left motion-safe:transition-transform motion-safe:duration-150"
						class:transition-none={!!panZoom.pan || !panZoom.adjusted}
						style:transform={panZoom.transform}
					>
						{@html zoomedSvg}
					</div>
				</div>
				<div
					class="absolute right-3 bottom-3 flex gap-1 rounded-lg border bg-background/90 p-1 shadow-sm"
				>
					<ZoomControls {panZoom} label="diagram" />
				</div>
			</div>
		</ZoomDialog>
	{:else}
		<p>Diagram failed to render</p>
		<p class="text-xs text-muted-foreground">{failure?.message}</p>
		<details>
			<summary>Show diagram source</summary>
			<pre class="overflow-auto text-xs">{source}</pre>
		</details>
		<button type="button" onclick={() => attempt++}>Retry</button>
	{/if}
</div>

<style>
	.diagram {
		--pele-bg: var(--background);
		--pele-fg: var(--foreground);
		--pele-muted: var(--muted-foreground);
		--pele-line: var(--muted-foreground);
		--pele-surface: var(--muted);
		--pele-surface-alt: var(--secondary);
		--pele-border: var(--muted-foreground);
	}
	.diagram :global(svg) {
		display: block;
		max-width: 100%;
		height: auto;
		margin: auto;
	}
	.zoomed :global(svg) {
		max-width: none;
	}
</style>
