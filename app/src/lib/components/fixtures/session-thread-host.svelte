<script lang="ts">
	import { setPlanPanel, type PlanPanel } from '#lib/teaching/plan-panel.js';
	import SessionThread from '../session-thread.svelte';

	let { id, attach }: { id: string; attach: Pick<PlanPanel, 'attachFiles' | 'attachFolder'> } =
		$props();
	setPlanPanel({
		watch: () => () => undefined,
		open: () => undefined,
		attachFiles: () => attach.attachFiles?.(),
		attachFolder: () => attach.attachFolder?.()
	});
</script>

<SessionThread {id} />
