<script lang="ts">
	import type { UserImage } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';
	import MessageImage from './message-image.svelte';

	let { images, align = 'end' }: { images: UserImage[]; align?: 'start' | 'end' } = $props();
</script>

{#if images.length}
	<div
		data-testid="message-images"
		class={cn('flex flex-wrap gap-1.5', align === 'end' ? 'justify-end' : 'justify-start')}
	>
		{#each images as image, index (`${image.sha256}-${index}`)}
			<MessageImage {image} />
		{/each}
	</div>
{/if}
