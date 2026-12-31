<script lang="ts">
	import type { DemoFrames, DemoPlace } from './demo-frames.svelte.js';

	let {
		frames,
		id,
		place,
		html,
		title,
		inverted,
		attached = true,
		onescape,
		onsenderror
	}: {
		frames: DemoFrames;
		id: string;
		place: DemoPlace;
		html: string;
		title: string;
		inverted: boolean;
		/** Whether the demo runs here now; a card far off screen keeps an empty slot of the same height. */
		attached?: boolean;
		onescape?: () => void;
		onsenderror?: (text: string) => void;
	} = $props();
	const shown = $derived(frames.state(id));
	let element = $state<HTMLDivElement>();

	$effect(() => frames.describe(id, { html, title, inverted }));
	$effect(() => frames.reconcile(id));
	$effect(() => {
		const slot = element;
		if (!slot || !attached) return;
		return frames.mount(id, place, slot, () => onescape?.());
	});

	/** The frame steps out before this element leaves the page, so it keeps running. */
	function retire(node: HTMLElement) {
		frames.release(node);
		return { duration: 0 };
	}
</script>

{#if shown.error}
	<div
		class="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive"
		data-testid="demo-error-chip"
	>
		<span class="font-medium">This demo threw an error</span>
		<span class="min-w-0 flex-1 truncate font-mono text-xs" title={shown.error}>
			{shown.error}
		</span>
		{#if onsenderror}<button
				type="button"
				class="rounded-md border border-destructive/40 px-2 py-1 text-xs font-medium hover:bg-destructive/15"
				onclick={() => onsenderror(`The demo "${title}" threw an error: ${shown.error}`)}
			>
				Send to teacher
			</button>{/if}
	</div>
{/if}
<div
	bind:this={element}
	out:retire|global
	data-testid={place === 'card' ? 'demo-slot' : 'lesson-demo-area'}
	style:--demo-height={`${shown.height ?? 360}px`}
	class={place === 'card'
		? 'mt-2 box-content h-(--demo-height) w-full rounded-lg border bg-white [&>iframe]:size-full'
		: 'min-h-0 flex-1 bg-white [&>iframe]:size-full'}
></div>
