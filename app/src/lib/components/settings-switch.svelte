<script lang="ts">
	import { Switch } from 'bits-ui';
	import { cn, type WithoutChildrenOrChild } from '#lib/utils.js';

	let {
		checked = $bindable(false),
		class: className,
		...restProps
	}: WithoutChildrenOrChild<Switch.RootProps> = $props();
</script>

<Switch.Root
	bind:checked
	class={cn('h-5 w-9 rounded-full bg-muted p-0.5 data-[state=checked]:bg-primary', className)}
	{...restProps}
>
	<Switch.Thumb
		class="block size-4 rounded-full bg-background transition-transform data-[state=checked]:translate-x-4"
	/>
</Switch.Root>
