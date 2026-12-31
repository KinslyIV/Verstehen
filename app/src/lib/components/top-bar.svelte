<script lang="ts">
	import { type Snippet } from 'svelte';
	import { Pin } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { compactMode } from '#lib/layout/compact-mode.svelte.js';
	import { cn } from '#lib/utils.js';
	import EdgeWatch from './edge-watch.svelte';

	let {
		class: className,
		pin = false,
		notices,
		children
	}: { class?: string; pin?: boolean; notices?: Snippet; children: Snippet } = $props();
	const edge = compactMode.top;
	let bar = $state<HTMLElement>();
	let root = $state<HTMLElement>();
	const overBar = {};

	$effect(() => (bar ? edge.attach(bar) : undefined));
	$effect(() => () => edge.pointerOver(overBar, false));

	const columnHolds = (left: number) => {
		const box = root?.getBoundingClientRect();
		return box !== undefined && left >= box.left && left < box.right;
	};
	const overSidebar = (event: PointerEvent) =>
		event.target instanceof Element && event.target.closest('[data-slot="sidebar"]') !== null;
</script>

<EdgeWatch
	{edge}
	side="top"
	active={compactMode.active}
	testid="top-bar-frame-edge"
	holds={columnHolds}
	ignores={overSidebar}
/>

<!-- Hidden, the bar floats over the content from a zero-height slot, so showing it resizes nothing. -->
<div
	bind:this={root}
	role="presentation"
	class="flex shrink-0 flex-col"
	onpointermove={() => edge.pointerOver(overBar, edge.revealed)}
	onpointerleave={() => edge.pointerOver(overBar, false)}
>
	<div
		role="presentation"
		class={compactMode.active ? 'relative z-30 h-0' : undefined}
		onfocusin={() => compactMode.active && edge.focusIn()}
		onfocusout={() => compactMode.active && edge.settle()}
	>
		<!-- The slide is clipped to the bar's own height, so it never paints over a notice above. -->
		<div
			class={compactMode.active
				? 'pointer-events-none absolute inset-x-0 top-0 h-9 overflow-hidden'
				: undefined}
		>
			<header
				bind:this={bar}
				data-testid="top-bar"
				data-hidden={compactMode.active && !edge.revealed ? '' : undefined}
				class={cn(
					'@container flex items-center gap-1 border-b',
					compactMode.slim ? 'h-9' : 'h-[calc(3rem+var(--safe-top))] pt-(--safe-top)',
					compactMode.active &&
						'pointer-events-auto bg-background transition-transform duration-150 motion-reduce:transition-none',
					compactMode.active && (edge.revealed ? 'translate-y-0' : '-translate-y-full'),
					className
				)}
			>
				{@render children()}
				{#if pin && compactMode.active}
					<Button
						variant="ghost"
						size="icon-sm"
						aria-label="Pin sidebar and top bar"
						title="Keep the sidebar and top bar visible"
						data-testid="top-bar-pin"
						class="size-7 text-muted-foreground hover:text-foreground @max-sm:hidden"
						onclick={() => compactMode.set(false)}
					>
						<Pin class="size-4" />
					</Button>
				{/if}
			</header>
		</div>
	</div>
	<div class={compactMode.active ? 'order-first' : undefined}>{@render notices?.()}</div>
</div>
