<script lang="ts">
	import { ImageOff } from '@lucide/svelte';
	import { getImage, type UserImage } from '#lib/api/client.js';
	import ZoomDialog from '#lib/components/zoom-dialog.svelte';

	let { image }: { image: UserImage } = $props();
	const sha256 = $derived(image.sha256);
	const extension = $derived(image.extension);
	let url = $state<string>();
	let failed = $state(false);
	let zoom = $state<ZoomDialog>();

	$effect(() => {
		const hash = sha256;
		const ext = extension;
		url = undefined;
		failed = false;
		const controller = new AbortController();
		let objectUrl: string | undefined;
		void getImage(hash, ext, controller.signal)
			.then((blob) => {
				if (controller.signal.aborted) return;
				objectUrl = URL.createObjectURL(blob);
				url = objectUrl;
			})
			.catch(() => {
				if (!controller.signal.aborted) failed = true;
			});
		return () => {
			controller.abort();
			if (objectUrl) URL.revokeObjectURL(objectUrl);
		};
	});
</script>

{#if url}
	<button
		type="button"
		aria-label="Zoom attached image"
		title="Zoom"
		data-testid="message-image"
		class="block cursor-zoom-in overflow-hidden rounded-lg border"
		onclick={() => zoom?.show()}
	>
		<img src={url} alt="Attached" draggable={false} class="size-20 object-cover" />
	</button>
	<ZoomDialog bind:this={zoom} label="Attached image, enlarged">
		<img
			src={url}
			alt="Zoomed view"
			draggable={false}
			style:width={`min(calc(100vw - 2rem), calc((100dvh - 2rem) * ${image.width} / ${image.height}))`}
			class="block h-auto rounded-lg"
		/>
	</ZoomDialog>
{:else}
	<span
		role="status"
		data-testid="message-image-pending"
		class="flex size-20 items-center justify-center rounded-lg border bg-muted text-muted-foreground"
		title={failed ? 'Image could not be loaded' : 'Loading image…'}
	>
		{#if failed}<ImageOff class="size-5" aria-label="Image could not be loaded" />{/if}
	</span>
{/if}
