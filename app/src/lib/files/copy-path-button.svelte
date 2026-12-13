<script lang="ts">
	import { onDestroy } from 'svelte';
	import { Check, Copy } from '@lucide/svelte';
	import { cn } from '#lib/utils.js';

	let { path, name, class: className }: { path: string; name: string; class?: string } = $props();
	let copied = $state(false);
	let resetTimer: ReturnType<typeof setTimeout> | undefined;

	async function copy() {
		try {
			await navigator.clipboard.writeText(path);
			copied = true;
			clearTimeout(resetTimer);
			resetTimer = setTimeout(() => {
				copied = false;
			}, 2000);
		} catch {
			/* Clipboard access may be unavailable in restricted contexts. */
		}
	}

	onDestroy(() => clearTimeout(resetTimer));
</script>

<button
	type="button"
	data-testid="copy-path-button"
	aria-label={copied ? `Copied path of ${name}` : `Copy path of ${name}`}
	title={copied ? 'Copied' : `Copy path (${path})`}
	class={cn(
		'inline-flex shrink-0 items-center justify-center rounded-sm p-1 text-muted-foreground hover:bg-accent hover:text-foreground coarse:size-11',
		className,
		copied && 'opacity-100'
	)}
	onclick={() => void copy()}
>
	{#if copied}
		<Check class="size-3 text-emerald-500" aria-hidden="true" />
	{:else}
		<Copy class="size-3" aria-hidden="true" />
	{/if}
</button>
