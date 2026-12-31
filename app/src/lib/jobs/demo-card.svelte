<script lang="ts">
	import { Download, Maximize2, Minimize2 } from '@lucide/svelte';
	import { downloadFile, slugFilename } from './download.js';
	import InvertSwitch from './invert-switch.svelte';
	import DemoFrame from './demo-frame.svelte';
	import { demoLoadMargin, demoFrameMounted, type DemoResult } from './jobs.js';

	let {
		result,
		inverted,
		oninvert,
		onsenderror
	}: {
		result: DemoResult;
		inverted: boolean;
		oninvert: (value: boolean) => void;
		onsenderror?: (text: string) => void;
	} = $props();
	let frameHeight = $state<number | null>(null);

	let card = $state<HTMLDialogElement>();
	let zoomed = $state(false);
	let heldHeight = $state(0);
	let area = $state<HTMLDivElement>();
	let unloadedAreaHeight = $state(0);
	let near = $state(false);
	const mounted = $derived(demoFrameMounted(near, zoomed));
	const placeholderStyle = $derived(`height: ${frameHeight ?? 360}px`);

	$effect(() => {
		if (!card) return;
		const root = card.closest<HTMLElement>('[data-slot="message-scroller-viewport"]');
		const sized = root ?? document.documentElement;
		let observer: IntersectionObserver | undefined;
		let observedHeight = -1;
		const watchNearness = () => {
			if (sized.clientHeight === observedHeight) return;
			observedHeight = sized.clientHeight;
			observer?.disconnect();
			observer = new IntersectionObserver(
				(entries) => {
					near = entries[entries.length - 1].isIntersecting;
					if (!near && area) unloadedAreaHeight = area.offsetHeight;
				},
				{ root, rootMargin: demoLoadMargin(observedHeight) }
			);
			observer.observe(card!);
		};
		const resizeObserver = new ResizeObserver(watchNearness);
		resizeObserver.observe(sized);
		return () => {
			resizeObserver.disconnect();
			observer?.disconnect();
		};
	});

	function toggleZoom() {
		if (!card) return;
		if (zoomed) return card.close();
		heldHeight = card.offsetHeight;
		zoomed = true;
		card.showModal();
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
				<div class="flex shrink-0 items-center gap-1.5">
					<InvertSwitch checked={inverted} label="Invert demo brightness" onchange={oninvert} />
					<button
						type="button"
						aria-label={zoomed ? 'Close zoomed demo' : 'Zoom demo'}
						title={zoomed ? 'Close' : 'Zoom'}
						onclick={toggleZoom}
						data-testid="demo-zoom"
						class="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
					>
						{#if zoomed}<Minimize2 class="size-3.5" />{:else}<Maximize2 class="size-3.5" />{/if}
					</button>
					<button
						type="button"
						aria-label="Download demo as HTML"
						title="Download as HTML"
						onclick={() =>
							downloadFile(`${slugFilename(result.title)}.html`, result.html, 'text/html')}
						data-testid="demo-download"
						class="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
					>
						<Download class="size-3.5" />
					</button>
				</div>
			</div>
			<div bind:this={area} style:min-height={mounted ? undefined : `${unloadedAreaHeight}px`}>
				{#if mounted}
					<DemoFrame
						html={result.html}
						title={result.title}
						{inverted}
						bind:height={frameHeight}
						onescape={() => card?.close()}
						{onsenderror}
					/>
				{:else}
					<div
						class="mt-2 box-content w-full rounded-lg border bg-white"
						style={placeholderStyle}
						data-testid="demo-placeholder"
					></div>
				{/if}
			</div>
		</div>
	</dialog>
	{#if zoomed}<div
			style:height={`${heldHeight}px`}
			aria-hidden="true"
			data-testid="demo-spacer"
		></div>{/if}
{/if}
