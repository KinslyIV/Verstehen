<script lang="ts">
	import { FileWarning } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';

	let {
		message,
		onretry,
		onclose
	}: { message: string; onretry?: () => void; onclose: () => void } = $props();
</script>

<div
	role="alert"
	data-testid="file-error"
	class="flex h-full flex-col items-center justify-center gap-3 p-6 text-center"
>
	<FileWarning class="size-6 text-muted-foreground" aria-hidden="true" />
	<p class="max-w-xs text-sm text-muted-foreground">{message}</p>
	<div class="flex gap-2">
		{#if onretry}<Button variant="outline" size="xs" onclick={onretry}>Retry</Button>{/if}
		<Button variant="ghost" size="xs" onclick={onclose}>Close tab</Button>
	</div>
</div>
