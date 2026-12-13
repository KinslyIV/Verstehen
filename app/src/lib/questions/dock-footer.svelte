<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Square } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';

	let {
		submitLabel,
		disabled,
		busy,
		compacting,
		onstop,
		models
	}: {
		submitLabel: string;
		disabled: boolean;
		busy: boolean;
		compacting: boolean;
		onstop: () => void;
		models?: Snippet;
	} = $props();
</script>

<InputGroup.Addon align="block-end" class="flex-wrap">
	<span aria-hidden="true" class="text-xs font-normal text-muted-foreground">
		{compacting ? 'compacting session…' : '↵ submits · ⇧↵ newline'}
	</span>
	<div class="ml-auto flex max-w-full min-w-0 items-center gap-2">
		{@render models?.()}
		{#if busy}<Button
				type="button"
				size="icon-sm"
				variant="ghost"
				aria-label="Stop"
				onclick={onstop}
			>
				<Square class="size-4" />
			</Button>{/if}
		<Button type="submit" size="sm" {disabled}>{submitLabel}</Button>
	</div>
</InputGroup.Addon>
