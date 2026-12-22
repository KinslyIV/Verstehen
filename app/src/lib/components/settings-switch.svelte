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
	class={cn(
		'inline-flex h-6 w-10 shrink-0 items-center rounded-full bg-muted-foreground/75 p-1 transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:opacity-50 data-[state=checked]:bg-primary',
		className
	)}
	{...restProps}
>
	<Switch.Thumb
		class="block size-4 rounded-full bg-background transition-transform data-[state=checked]:translate-x-4"
	/>
</Switch.Root>
