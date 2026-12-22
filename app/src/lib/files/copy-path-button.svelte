<script lang="ts">
	import { Check, Copy, TriangleAlert } from '@lucide/svelte';
	import { pathClipboard } from './copy-path.svelte.js';
	import { cn } from '#lib/utils.js';

	let { path, name, class: className }: { path: string; name: string; class?: string } = $props();
	const clipboard = pathClipboard();
	const copied = $derived(clipboard.message === 'Copied');
</script>

<button
	type="button"
	data-testid="copy-path-button"
	aria-label={copied
		? `Copied path of ${name}`
		: clipboard.message
			? `Copy failed for ${name}`
			: `Copy path of ${name}`}
	title={clipboard.message ?? `Copy path (${path})`}
	class={cn(
		'inline-flex size-8 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none coarse:size-11',
		className,
		copied && 'text-success opacity-100'
	)}
	onclick={() => void clipboard.copy(path)}
>
	{#if copied}
		<Check class="size-4" aria-hidden="true" />
	{:else if clipboard.message}
		<TriangleAlert class="size-4 text-destructive" aria-hidden="true" />
	{:else}
		<Copy class="size-4" aria-hidden="true" />
	{/if}
</button>
