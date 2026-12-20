<script lang="ts">
	import { Undo2 } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';

	/** Shown while its `group/revert` ancestor is hovered or holds focus. `action` names what it reverts. */
	let { action, onrevert }: { action: string; onrevert: () => void } = $props();
</script>

<Button
	type="button"
	variant="ghost"
	size="icon-xs"
	data-testid="revert-button"
	aria-label={`Revert ${action}`}
	title="Revert"
	class="pointer-events-none text-muted-foreground/70 opacity-0 transition-opacity group-focus-within/revert:pointer-events-auto group-focus-within/revert:opacity-100 group-hover/revert:pointer-events-auto group-hover/revert:opacity-100 hover:text-foreground"
	onclick={onrevert}
>
	<Undo2 class="size-3.5" aria-hidden="true" />
</Button>
