<script lang="ts">
	import { ImageIcon, LoaderCircle, X } from '@lucide/svelte';
	import {
		MAX_USER_IMAGES,
		TEXT_ONLY_NOTICE,
		type ComposerImages
	} from './composer-images.svelte.js';

	let {
		images,
		acceptsImages = true,
		disabled = false
	}: { images: ComposerImages; acceptsImages?: boolean; disabled?: boolean } = $props();
	const notice = $derived(
		acceptsImages
			? images.excess
				? `At most ${MAX_USER_IMAGES} images per message — remove ${images.excess} to send.`
				: images.notice === TEXT_ONLY_NOTICE
					? null
					: images.notice
			: images.items.length
				? `${TEXT_ONLY_NOTICE}. Remove the attached images to send.`
				: images.notice
	);

	$effect(() => {
		if (acceptsImages && images.notice === TEXT_ONLY_NOTICE) images.notice = null;
	});
</script>

{#if images.items.length}
	<ul
		data-testid="composer-images"
		aria-label="Attached images"
		class="flex w-full flex-wrap gap-1.5 px-1 pt-1"
	>
		{#each images.items as item (item.id)}
			<li
				data-testid="composer-image"
				data-status={item.status}
				title={item.error ?? item.name}
				class="relative size-14 overflow-hidden rounded-lg border bg-muted"
			>
				{#if item.previewUrl}
					<img src={item.previewUrl} alt={item.name} class="size-full object-cover" />
				{:else}
					<ImageIcon class="m-auto size-full p-4 text-muted-foreground" aria-hidden="true" />
				{/if}
				{#if item.status === 'uploading'}
					<span class="absolute inset-0 flex items-center justify-center bg-background/60">
						<LoaderCircle class="size-4 animate-spin" role="status" aria-label="Uploading" />
					</span>
				{:else if item.status === 'failed'}
					<span class="absolute inset-0 bg-destructive/30 ring-2 ring-destructive ring-inset"
					></span>
				{/if}
				<button
					type="button"
					aria-label="Remove image {item.name}"
					{disabled}
					class="absolute top-0.5 right-0.5 rounded-full bg-background/80 p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
					onclick={() => images.remove(item.id)}
				>
					<X class="size-3" aria-hidden="true" />
				</button>
			</li>
		{/each}
	</ul>
	{#each images.items.filter((item) => item.error) as item (item.id)}
		<p
			role="alert"
			class="w-full px-2 text-left text-xs text-destructive"
			data-testid="composer-image-error"
		>
			{item.name}: {item.error}
		</p>
	{/each}
{/if}
{#if notice}
	<p
		role="alert"
		class="w-full px-2 text-left text-xs text-destructive"
		data-testid="composer-images-notice"
	>
		{notice}
	</p>
{/if}
