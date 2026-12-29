<script lang="ts">
	import { setPlanPanel, type PlanPanel } from '#lib/teaching/plan-panel.js';
	import SessionThread from '../session-thread.svelte';

	let {
		id,
		attach = {},
		onwatch
	}: {
		id: string;
		attach?: Pick<PlanPanel, 'attachFiles' | 'attachFolder'>;
		/** Receives the thread's jump to a teaching step, as the plan panel does. */
		onwatch?: (jump: Parameters<PlanPanel['watch']>[1]) => void;
	} = $props();
	setPlanPanel({
		watch: (_, jump) => {
			onwatch?.(jump);
			return () => undefined;
		},
		open: () => undefined,
		attachFiles: () => attach.attachFiles?.(),
		attachFolder: () => attach.attachFolder?.()
	});
</script>

<SessionThread {id} />
