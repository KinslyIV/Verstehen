<script lang="ts">
	import { ImageOff } from '@lucide/svelte';
	import { getImage, type UserImage } from '#lib/api/client.js';
	import SendToPadButton from '#lib/plugins/send-to-pad-button.svelte';
	import type { DrawingPadItem } from '#lib/plugins/types.js';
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

	function readDataUrl(blob: Blob): Promise<string> {
		return new Promise((resolve, reject) => {
			const reader = new FileReader();
			reader.onload = () => resolve(reader.result as string);
			reader.onerror = () => reject(reader.error);
			reader.readAsDataURL(blob);
		});
	}

	async function padItem(): Promise<DrawingPadItem> {
		const { width, height } = image;
		const mimeType = `image/${extension}`;
		const blob = new Blob([await getImage(sha256, extension)], { type: mimeType });
		return {
			kind: 'image',
			mimeType,
			dataUrl: await readDataUrl(blob),
			width,
			height,
			label: 'Image'
		};
	}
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
			style:width={`min(100vw, calc(100dvh * ${image.width} / ${image.height}))`}
			class="block h-auto"
		/>
		<SendToPadButton
			item={padItem}
			class="absolute top-3 right-14 rounded-md bg-black/70 px-1 text-white ring-1 ring-white/40"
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
