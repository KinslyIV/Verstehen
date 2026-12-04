<script lang="ts">
	import { getContext } from 'svelte';
	import { renderMermaid, renderMermaidNow } from './mermaid-render';
	import { streamingContextKey } from './streaming-context';
	import CopyButton from './copy-button.svelte';
	const STREAMING_RENDER_INTERVAL_MS = 250;
	let { source }: { source: string } = $props();
	const isStreaming = getContext<(() => boolean) | undefined>(streamingContextKey);
	let attempt = $state(0);
	let expanded = $state(false);
	let svg = $state<string | null>(null);
	let failure = $state<{ source: string; message: string } | null>(null);
	let lastRenderAt = 0;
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
			controller.abort();
		};
	});
</script>

<svelte:window
	onkeydown={(event) => {
		if (
			event.key === 'Escape' &&
			!event.defaultPrevented &&
			expanded &&
			!document.querySelector(
				'[data-slot="dialog-content"], [data-popover-content][data-state="open"]'
			)
		) {
			event.preventDefault();
			expanded = false;
		}
	}}
/>

<div
	class="my-4 rounded-lg border border-border bg-background p-3"
	class:expanded
	data-mermaid-focus={expanded ? '' : undefined}
	data-testid="md-mermaid"
>
	{#if svg === null && !failed}<div aria-busy="true" class="p-4 text-sm text-muted-foreground">
			Rendering diagram…
		</div>
	{:else if svg !== null && !failed}
		<div class="diagram overflow-auto">{@html svg}</div>
		<div class="flex justify-end gap-2">
			<CopyButton text={source} label="Copy diagram source" /><button
				type="button"
				class="text-xs text-muted-foreground"
				aria-label="Expand diagram"
				onclick={() => (expanded = !expanded)}
			>
				{expanded ? 'Collapse' : 'Expand'}
			</button>
		</div>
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
	.expanded {
		position: fixed;
		inset: 1rem;
		z-index: 50;
		margin: 0;
		overflow: auto;
	}
</style>
