<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Pin, PinOff } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { topBar } from '#lib/layout/top-bar.svelte.js';
	import { cn } from '#lib/utils.js';

	let {
		class: className,
		pin = false,
		children
	}: { class?: string; pin?: boolean; children: Snippet } = $props();
	let bar = $state<HTMLElement>();

	$effect(() => (bar ? topBar.attach(bar) : undefined));
</script>

<!-- Hidden, the bar floats over the content from a zero-height slot, so showing it resizes nothing. -->
<div
	role="presentation"
	class={cn('shrink-0', topBar.hides && 'relative z-30 h-0')}
	onpointerenter={() => topBar.hides && topBar.pointerEnter()}
	onpointerleave={() => topBar.hides && topBar.pointerLeave()}
	onfocusin={() => topBar.hides && topBar.focusIn()}
	onfocusout={() => topBar.hides && topBar.settle()}
>
	{#if topBar.hides}
		<div aria-hidden="true" class="absolute inset-x-0 top-0 h-1.5" data-testid="top-bar-edge"></div>
	{/if}
	<header
		bind:this={bar}
		data-testid="top-bar"
		data-hidden={topBar.hides && !topBar.revealed ? '' : undefined}
		class={cn(
			'@container flex items-center gap-1 border-b',
			topBar.compact ? 'h-9' : 'h-[calc(3rem+var(--safe-top))] pt-(--safe-top)',
			topBar.hides &&
				'absolute inset-x-0 top-0 bg-background transition-transform duration-150 motion-reduce:transition-none',
			topBar.hides && !topBar.revealed && '-translate-y-full',
			className
		)}
	>
		{@render children()}
		{#if pin && topBar.compact}
			<Button
				variant="ghost"
				size="icon-sm"
				aria-label="Pin top bar"
				title={topBar.autoHide
					? 'Keep the top bar visible'
					: 'Hide the top bar until the pointer reaches the top edge'}
				aria-pressed={!topBar.autoHide}
				data-testid="top-bar-pin"
				class="text-muted-foreground hover:text-foreground @max-sm:hidden"
				onclick={() => topBar.set(!topBar.autoHide)}
			>
				{#if topBar.autoHide}<PinOff class="size-4" />{:else}<Pin class="size-4" />{/if}
			</Button>
		{/if}
	</header>
</div>
