<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLInputAttributes } from 'svelte/elements';

	type Props = HTMLInputAttributes & {
		id: string;
		label: string;
		compact?: boolean;
		hint?: Snippet;
	};

	let {
		id,
		label,
		value = $bindable(''),
		compact = false,
		hint,
		class: className = '',
		...input
	}: Props = $props();
</script>

<div class={compact ? 'space-y-1' : 'space-y-1.5'}>
	<label for={id} class={compact ? 'block text-xs' : 'block text-sm'}>{label}</label>
	<input
		{id}
		class={[
			'h-9 w-full min-w-0 rounded-md border bg-background px-3 text-sm disabled:opacity-50',
			className
		]}
		bind:value
		{...input}
	/>
	{@render hint?.()}
</div>
