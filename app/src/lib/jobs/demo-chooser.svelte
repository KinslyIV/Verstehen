<script module lang="ts">
	export interface DemoChoice {
		id: string;
		title: string;
		/** A note after the title; `failed` shows it in red. */
		note?: string;
		failed?: boolean;
	}
</script>

<script lang="ts">
	import { ChevronDown } from '@lucide/svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';

	let {
		choices,
		selectedId,
		onselect,
		onopen,
		dotLabel,
		placeholder = ''
	}: {
		choices: DemoChoice[];
		selectedId: string;
		onselect: (id: string) => void;
		onopen?: () => void;
		/** Words of a dot beside the selected title; no dot when absent. */
		dotLabel?: string;
		/** What the button says while nothing is selected. */
		placeholder?: string;
	} = $props();
	const selected = $derived(choices.find((choice) => choice.id === selectedId));
</script>

<DropdownMenu.Root onOpenChange={(open) => open && onopen?.()}>
	<DropdownMenu.Trigger>
		{#snippet child({ props })}
			<button
				{...props}
				type="button"
				aria-label="Choose demo"
				data-testid="demo-chooser"
				class="relative flex h-7 min-w-0 items-center gap-1.5 rounded-md px-1.5 text-[13px] font-medium hover:bg-muted"
			>
				<span class="truncate">{selected?.title ?? placeholder}</span>
				{#if dotLabel}
					<span
						class="size-1.5 shrink-0 rounded-full bg-primary"
						role="status"
						aria-label={dotLabel}
						data-testid="chooser-dot"
					></span>
				{/if}
				<ChevronDown class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
			</button>
		{/snippet}
	</DropdownMenu.Trigger>
	<DropdownMenu.Content align="start" class="max-h-80 min-w-56 overflow-y-auto">
		{#each choices as choice (choice.id)}
			<DropdownMenu.Item
				data-testid="demo-choice"
				onSelect={() => onselect(choice.id)}
				class={choice.id === selectedId ? 'bg-accent' : undefined}
			>
				<span class="min-w-0 flex-1 truncate">{choice.title}</span>
				{#if choice.note}
					<span
						class={[
							'shrink-0 text-xs',
							choice.failed ? 'text-destructive' : 'text-muted-foreground'
						]}
					>
						{choice.note}
					</span>
				{/if}
			</DropdownMenu.Item>
		{/each}
	</DropdownMenu.Content>
</DropdownMenu.Root>
