<script lang="ts">
	import type { UserImage } from '#lib/api/client.js';
	import MessageImage from './message-image.svelte';

	let { images }: { images: UserImage[] } = $props();
</script>

{#if images.length}
	<div data-testid="message-images" class="flex flex-wrap justify-end gap-1.5">
		{#each images as image, index (`${image.sha256}-${index}`)}
			<MessageImage {image} />
		{/each}
	</div>
{/if}
