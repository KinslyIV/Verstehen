<script lang="ts">
	import { Dumbbell, MessageSquare } from '@lucide/svelte';
	import CoverageRing from '#lib/graph/coverage-ring.svelte';
	import { phaseLabel } from '#lib/teaching/phases.js';
	import type { SessionController } from './controller.svelte.js';

	/** The session header's phase chip, and the coverage ring for teaching sessions. */
	let { controller }: { controller: SessionController } = $props();
</script>

{#if controller.record}
	<span
		data-testid="phase-chip"
		data-phase={controller.isPractice ? 'practice' : controller.isChat ? 'chat' : controller.phase}
		class="flex shrink-0 items-center gap-1 rounded-md bg-muted px-2 py-1 text-xs font-medium text-muted-foreground"
	>
		{#if controller.isPractice}
			<Dumbbell class="size-3" aria-hidden="true" /> Practice
		{:else if controller.isChat}
			<MessageSquare class="size-3" aria-hidden="true" /> Chat
		{:else}
			{phaseLabel[controller.phase]}
		{/if}
	</span>
	{#if !controller.isPractice && !controller.isChat}
		<CoverageRing
			sessionId={controller.id}
			coverage={controller.record.coverage}
			onextract={() => controller.refreshCoverage()}
		/>
	{/if}
{/if}
