<script lang="ts">
	import { onDestroy } from 'svelte';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { sidePanelHost } from '#lib/layout/side-panel-host.svelte.js';
	import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
	import DemoControls from './demo-controls.svelte';
	import { DemoFrames } from './demo-frames.svelte.js';
	import DemoSlot from './demo-slot.svelte';
	import { holdReading } from './hold-reading.js';
	import type { LessonDemos } from './lesson-demos.svelte.js';
	import { demoLoadMargin, demoFrameMounted, DEMO_NEAR_MS, type DemoResult } from './jobs.js';

	let {
		result,
		inverted,
		oninvert,
		onsenderror,
		lesson,
		id
	}: {
		result: DemoResult;
		inverted: boolean;
		oninvert: (value: boolean) => void;
		onsenderror?: (text: string) => void;
		/** The lesson this card belongs to, which can dock the demo in its Demos tab; none keeps it here. */
		lesson?: LessonDemos;
		/** The demo's id in the lesson (its delivery marker). */
		id?: string;
	} = $props();

	const ownFrames = new DemoFrames(() => 'card');
	onDestroy(() => ownFrames.dispose());
	const frames = $derived(lesson?.frames ?? ownFrames);
	const key = $derived(id ?? 'demo');
	const docked = $derived(Boolean(lesson && id && lesson.homeOf(id) === 'panel'));
	const canDock = $derived(Boolean(lesson && id) && layout.tier !== 'phone');

	let card = $state<HTMLDialogElement>();
	let zoomed = $state(false);
	let heldHeight = $state(0);
	let area = $state<HTMLDivElement>();
	let unloadedAreaHeight = $state(0);
	let nearSettled = $state(false);
	const mounted = $derived(demoFrameMounted(nearSettled, zoomed) && !docked);

	/** A card passed in a quick scroll starts nothing: it must stay near for a moment first. */
	$effect(() => {
		if (!card) return;
		const root = card.closest<HTMLElement>('[data-slot="message-scroller-viewport"]');
		const sized = root ?? document.documentElement;
		let observer: IntersectionObserver | undefined;
		let observedHeight = -1;
		let dwell: ReturnType<typeof setTimeout> | undefined;
		const watchNearness = () => {
			if (sized.clientHeight === observedHeight) return;
			observedHeight = sized.clientHeight;
			observer?.disconnect();
			observer = new IntersectionObserver(
				(entries) => {
					clearTimeout(dwell);
					if (entries[entries.length - 1].isIntersecting) {
						dwell = setTimeout(() => (nearSettled = true), DEMO_NEAR_MS);
						return;
					}
					if (area) unloadedAreaHeight = area.offsetHeight;
					nearSettled = false;
				},
				{ root, rootMargin: demoLoadMargin(observedHeight) }
			);
			observer.observe(card!);
		};
		const resizeObserver = new ResizeObserver(watchNearness);
		resizeObserver.observe(sized);
		return () => {
			clearTimeout(dwell);
			resizeObserver.disconnect();
			observer?.disconnect();
		};
	});

	/** Unloading a frame leaves memory to collect once the page is quiet. */
	$effect(() => {
		if (mounted) return () => scheduleCleanup();
	});

	/** The card changes height when its demo goes to or comes from the tab: the reading position stays. */
	let restoreReading: (() => void) | undefined;
	$effect.pre(() => {
		void docked;
		restoreReading = card ? holdReading(card) : undefined;
	});
	$effect(() => {
		void docked;
		restoreReading?.();
		restoreReading = undefined;
	});
	$effect(() => {
		if (docked && zoomed) card?.close();
	});
	$effect(() => {
		const wanted = lesson?.pendingFocus;
		if (!lesson || !wanted || wanted.side !== 'card' || wanted.id !== id || docked || !card) return;
		void sidePanelHost.mainTab;
		const button = card.querySelector<HTMLElement>('[data-testid="demo-move-to-panel"]');
		button?.focus({ preventScroll: true });
		// The conversation may still be coming back from the main pane; the effect runs again when it does.
		if (document.activeElement === button) lesson.pendingFocus = null;
	});

	function toggleZoom() {
		if (!card) return;
		if (zoomed) return card.close();
		heldHeight = card.offsetHeight;
		zoomed = true;
		card.showModal();
	}

	function moveToPanel(keyboard: boolean) {
		if (zoomed) card?.close();
		if (lesson && id) lesson.showInPanel(id, keyboard);
	}

	function moveBack(keyboard: boolean) {
		if (lesson && id) lesson.moveBack(id, keyboard);
	}
</script>

{#if result.html.length === 0}
	<div class="rounded-xl border bg-card p-4 text-card-foreground" data-testid="demo-card-failed">
		<div
			class="flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase"
		>
			Interactive demo
			<span class="rounded bg-destructive/15 px-1.5 py-0.5 text-destructive">failed</span>
		</div>
		<p class="mt-2 text-sm text-muted-foreground">
			{result.notes ?? 'The demo could not be built.'}
		</p>
	</div>
{:else}
	<dialog
		bind:this={card}
		aria-label={result.title}
		onclose={() => (zoomed = false)}
		onclick={(event) => event.target === card && card?.close()}
		data-testid="demo-card"
		class="static m-0 block h-auto w-full max-w-none overflow-visible bg-transparent p-0 text-inherit backdrop:bg-black/60 open:fixed open:inset-0 open:m-auto open:h-fit open:max-h-[calc(100dvh-1rem)] open:w-[min(calc(100vw-1rem),80rem)] open:overflow-auto open:rounded-xl"
	>
		<div class="rounded-xl border bg-card p-4 text-card-foreground">
			<div class="flex items-center justify-between gap-2">
				<div class="flex min-w-0 items-baseline gap-2">
					<span class="shrink-0 text-xs font-medium tracking-wide text-muted-foreground uppercase">
						Interactive demo
					</span>
					<span class="truncate text-xs font-medium tracking-wide">{result.title}</span>
				</div>
				{#if docked}
					<div class="flex shrink-0 items-center gap-2" data-testid="demo-docked-row">
						<span class="text-xs text-muted-foreground">In the Demos panel</span>
						<button
							type="button"
							class="rounded-md border px-2 py-1 text-xs font-medium hover:bg-accent"
							onclick={() => id && lesson?.showInPanel(id, false)}
							data-testid="demo-show-in-panel"
						>
							Show
						</button>
						<button
							type="button"
							class="rounded-md border px-2 py-1 text-xs font-medium hover:bg-accent"
							onclick={(event) => moveBack(event.detail === 0)}
							data-testid="demo-move-back"
						>
							Move back
						</button>
					</div>
				{:else}
					<DemoControls
						title={result.title}
						html={result.html}
						{inverted}
						{oninvert}
						{zoomed}
						ontogglezoom={toggleZoom}
						onmovetopanel={canDock ? moveToPanel : undefined}
					/>
				{/if}
			</div>
			{#if !docked}
				<div bind:this={area} style:min-height={mounted ? undefined : `${unloadedAreaHeight}px`}>
					<DemoSlot
						{frames}
						id={key}
						place="card"
						html={result.html}
						title={result.title}
						{inverted}
						attached={mounted}
						onescape={() => card?.close()}
						{onsenderror}
					/>
				</div>
			{/if}
		</div>
	</dialog>
	{#if zoomed}<div
			style:height={`${heldHeight}px`}
			aria-hidden="true"
			data-testid="demo-spacer"
		></div>{/if}
{/if}
