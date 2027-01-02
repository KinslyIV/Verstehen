<script lang="ts">
	import { setPlanPanel, type PlanPanel } from '#lib/teaching/plan-panel.js';
	import type { SessionDetail } from '#lib/api/client.js';
	import type { SessionController } from '#lib/session/controller.svelte.js';
	import type { PreloadedSession } from '#lib/session/preload.js';
	import SessionThread from '../session-thread.svelte';

	let {
		id,
		initial,
		attach = {},
		onjump
	}: {
		id: string;
		initial?: SessionDetail | PreloadedSession;
		attach?: Pick<PlanPanel, 'attachFiles' | 'attachFolder'>;
		onjump?: (jump: Parameters<PlanPanel['watch']>[1]) => void;
	} = $props();
	let watched = $state.raw<SessionController>();
	setPlanPanel({
		watch: (controller, jump) => {
			watched = controller;
			onjump?.(jump);
			return () => undefined;
		},
		open: () => undefined,
		attachFiles: () => attach.attachFiles?.(),
		attachFolder: () => attach.attachFolder?.()
	});
</script>

<SessionThread {id} {initial} />
{#if watched}
	<h1>{watched.record?.title}</h1>
	<aside aria-label="Plan">{watched.plan?.nodes[0]?.title}</aside>
{/if}
