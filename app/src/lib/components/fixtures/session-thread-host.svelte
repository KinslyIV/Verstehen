<script lang="ts">
	import { setPlanPanel, type PlanPanel } from '#lib/teaching/plan-panel.js';
	import SessionThread from '../session-thread.svelte';

	let {
		id,
		attach = {},
		onjump
	}: {
		id: string;
		attach?: Pick<PlanPanel, 'attachFiles' | 'attachFolder'>;
		onjump?: (jump: Parameters<PlanPanel['watch']>[1]) => void;
	} = $props();
	setPlanPanel({
		watch: (_, jump) => {
			onjump?.(jump);
			return () => undefined;
		},
		open: () => undefined,
		attachFiles: () => attach.attachFiles?.(),
		attachFolder: () => attach.attachFolder?.()
	});
</script>

<SessionThread {id} />
