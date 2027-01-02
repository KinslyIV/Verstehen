<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import { getImage, type ToolResult } from '#lib/api/client.js';
	import ZoomDialog from '#lib/components/zoom-dialog.svelte';
	import ImagePlaceholder from '#lib/components/image-placeholder.svelte';
	import { shownImage } from './image.js';
	let { result }: { result?: ToolResult } = $props();
	const image = $derived(shownImage(result?.details));
	const source = $derived(
		image ? `${image.sha256}.${image.mime_type === 'image/png' ? 'png' : 'jpeg'}` : undefined
	);
	let url = $state<string>();
	let failed = $state(false);
	let zoom = $state<ZoomDialog>();

	$effect(() => {
		const current = source;
		url = undefined;
		failed = false;
		if (!current) return;
		const controller = new AbortController();
		let objectUrl: string | undefined;
		void getImage(
			current.slice(0, 64),
			current.endsWith('.png') ? 'png' : 'jpeg',
			controller.signal
		)
			.then((blob) => {
				if (controller.signal.aborted) return;
				objectUrl = URL.createObjectURL(blob);
				url = objectUrl;
			})
			.catch(() => {
				if (!controller.signal.aborted) failed = true;
			});
		return () => {
			controller.abort(ABORTED);
			if (objectUrl) URL.revokeObjectURL(objectUrl);
		};
	});
</script>

{#if !result || result.is_error}
	<p class="py-1 text-xs text-muted-foreground">show_image</p>
{:else if !image}
	<p class="py-4 text-sm text-muted-foreground">Image shown, but it could not be displayed.</p>
{:else}
	<figure
		class="mx-auto my-4 w-fit max-w-full min-w-[min(100%,18rem)]"
		data-testid={url ? 'image-card' : undefined}
	>
		{#if url}<button
				type="button"
				aria-label="Zoom image"
				title="Zoom"
				onclick={() => zoom?.show()}
				data-testid="image-zoom"
				class="mx-auto block max-w-full cursor-zoom-in"
			>
				<img
					src={url}
					alt={image.caption ?? image.path.split(/[\\/]/).pop() ?? 'image'}
					width={image.width}
					height={image.height}
					class="block h-auto max-h-[60vh] w-auto max-w-full rounded-lg"
					draggable={false}
				/>
			</button>{:else}<ImagePlaceholder width={image.width} height={image.height}>
				{failed ? 'Image snapshot could not be loaded.' : 'Loading image…'}
			</ImagePlaceholder>{/if}
		<figcaption class="mt-2 w-0 min-w-full space-y-1 text-sm text-muted-foreground">
			<div class="flex items-baseline gap-2 wrap-anywhere">
				<span class="text-xs font-medium tracking-wide uppercase">
					Image
				</span>{#if image.caption}<span data-testid="image-caption">{image.caption}</span>{/if}
			</div>
			<p class="truncate text-xs" title={image.path} dir="rtl"><bdi dir="ltr">{image.path}</bdi></p>
		</figcaption>
	</figure>
	{#if url}<ZoomDialog bind:this={zoom} label="Image, enlarged">
			<img
				src={url}
				alt="Zoomed view"
				draggable={false}
				style:width={`min(100vw, calc(100dvh * ${image.width} / ${image.height}))`}
				class="block h-auto"
			/>
		</ZoomDialog>{/if}
{/if}
