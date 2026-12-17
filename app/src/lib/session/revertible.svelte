<script lang="ts">
	import type { Snippet } from 'svelte';
	import RevertButton from './revert-button.svelte';

	/** A learner action's card or line with its Revert below; tapping it on a touch screen shows Revert. */
	let { action, onrevert, children }: { action: string; onrevert?: () => void; children: Snippet } =
		$props();
</script>

<div class="group/revert outline-none" tabindex="-1">
	{@render children()}
	{#if onrevert}<div class="mt-1 flex justify-end">
			<RevertButton {action} {onrevert} />
		</div>{/if}
</div>
