<script module lang="ts">
	export interface SelectOption {
		value: string;
		label: string;
		disabled?: boolean;
	}
</script>

<script lang="ts">
	import { Check, ChevronDown } from '@lucide/svelte';
	import { Select } from 'bits-ui';
	import { cn } from '#lib/utils.js';
	import type { ComponentProps } from 'svelte';

	let {
		options,
		value,
		onValueChange,
		placeholder = '',
		variant = 'field',
		disabled = false,
		class: className,
		...attributes
	}: Pick<
		ComponentProps<typeof Select.Trigger>,
		'id' | 'aria-label' | 'aria-labelledby' | 'aria-describedby' | 'class'
	> & {
		'data-testid'?: string;
		options: SelectOption[];
		value: string;
		onValueChange: (value: string) => void;
		placeholder?: string;
		variant?: 'field' | 'ghost';
		disabled?: boolean;
	} = $props();

	const label = $derived(options.find((option) => option.value === value)?.label ?? placeholder);
</script>

<Select.Root type="single" items={options} {disabled} bind:value={() => value, onValueChange}>
	<Select.Trigger
		{...attributes}
		class={cn(
			'flex min-w-0 items-center justify-between rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50',
			variant === 'ghost'
				? 'h-7 gap-1.5 px-1.5 text-[13px] font-medium hover:bg-muted'
				: 'h-9 gap-2 border border-border bg-background px-2.5 text-sm hover:bg-muted/50',
			className
		)}
	>
		<span class="truncate">{label}</span>
		<ChevronDown class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
	</Select.Trigger>
	<Select.Portal>
		<Select.Content
			align="start"
			sideOffset={4}
			class="z-50 max-h-[min(20rem,var(--bits-select-content-available-height))] max-w-(--bits-select-content-available-width) min-w-[max(9rem,var(--bits-select-anchor-width))] overflow-y-auto rounded-md border border-border bg-popover p-1 text-popover-foreground shadow-md"
		>
			{#each options as option (option.value)}
				<Select.Item
					{...option}
					aria-disabled={option.disabled || undefined}
					class="flex cursor-default items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none data-highlighted:bg-accent data-highlighted:text-accent-foreground data-selected:bg-accent data-disabled:opacity-50"
				>
					{#snippet children({ selected })}
						<span class="min-w-0 flex-1 truncate">{option.label}</span>
						<Check class={cn('size-4 shrink-0', !selected && 'invisible')} aria-hidden="true" />
					{/snippet}
				</Select.Item>
			{/each}
		</Select.Content>
	</Select.Portal>
</Select.Root>
