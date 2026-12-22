<script lang="ts">
	import { X } from '@lucide/svelte';
	import { cn } from '#lib/utils.js';
	import { fileName } from './preview.js';

	let {
		kind,
		tabs,
		activePath,
		inline = false,
		onactivate,
		onclose
	}: {
		kind: 'file' | 'note';
		tabs: readonly { path: string; exists?: boolean }[];
		activePath: string | null | undefined;
		inline?: boolean;
		onactivate: (path: string) => void;
		onclose: (path: string) => void;
	} = $props();

	export function focusActive() {
		strip?.querySelector<HTMLElement>('[aria-selected="true"]')?.focus();
	}
	let width = $state(0);
	let strip = $state<HTMLDivElement>();
	$effect(() => {
		if (width && activePath)
			strip?.querySelector('[aria-selected="true"]')?.parentElement?.scrollIntoView({
				block: 'nearest',
				inline: 'nearest'
			});
	});
</script>

<div
	bind:this={strip}
	bind:clientWidth={width}
	role="tablist"
	aria-label="Open {kind}s"
	class={cn(
		'flex gap-1 overflow-x-auto',
		inline ? 'min-w-0 flex-1 items-center' : 'shrink-0 border-b bg-sidebar/60 px-1.5 pt-0.5'
	)}
	data-testid="{kind}-tabs"
>
	{#each tabs as tab (tab.path)}
		{@const active = tab.path === activePath}
		{@const name = fileName(tab.path)}
		<div
			class={cn(
				'flex max-w-full shrink-0 items-center pr-0.5 text-[13px]',
				inline
					? cn(
							'rounded-md',
							active
								? 'bg-accent font-medium text-foreground'
								: 'text-muted-foreground hover:bg-accent/60 hover:text-foreground'
						)
					: cn(
							'rounded-t-md border-b-2',
							active
								? 'border-foreground/70 bg-background font-medium'
								: 'border-transparent text-muted-foreground hover:bg-accent/70'
						)
			)}
		>
			<button
				type="button"
				role="tab"
				aria-selected={active}
				title={tab.path}
				class={cn('max-w-48 min-w-0 truncate px-2', inline ? 'h-7 coarse:h-10' : 'h-8 coarse:h-11')}
				class:line-through={tab.exists === false}
				onclick={() => onactivate(tab.path)}
			>
				{name}
			</button>
			<button
				type="button"
				class={cn(
					'grid shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-background/60 hover:text-foreground',
					inline ? 'size-6 coarse:size-9' : 'size-7 coarse:size-10'
				)}
				aria-label="Close {name}"
				title="Close {name}"
				onclick={() => onclose(tab.path)}
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		</div>
	{/each}
</div>
