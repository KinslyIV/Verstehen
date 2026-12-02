<script lang="ts">
	import { renderMermaid } from './mermaid-render';
	import CopyButton from './copy-button.svelte';
	let { source }: { source: string } = $props();
	let attempt = $state(0);
	let expanded = $state(false);
	let svg = $state<string | null>(null);
	let error = $state<string | null>(null);
	$effect(() => {
		void attempt;
		const controller = new AbortController();
		svg = null;
		error = null;
		renderMermaid(source, controller.signal)
			.then((result) => {
				if (!controller.signal.aborted) svg = result;
			})
			.catch((reason) => {
				if (!controller.signal.aborted)
					error = reason instanceof Error ? reason.message : String(reason);
			});
		return () => {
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
	{#if svg === null && error === null}<div
			aria-busy="true"
			class="p-4 text-sm text-muted-foreground"
		>
			Rendering diagram…
		</div>
	{:else if svg !== null}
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
		<p class="text-xs text-muted-foreground">{String(error)}</p>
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
