<script lang="ts">
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { sidePanelNotices } from '#lib/layout/side-panel-notices.svelte.js';
	import SidePanelNotice from './side-panel-notice.svelte';

	/** Messages about new things in other sessions' side-panel tabs. A polite live region that never takes focus. */
	function open(notice: (typeof sidePanelNotices.messages)[number]) {
		sidePanelNotices.open(notice);
		void goto(resolve('/(lesson)/session/[id]', { id: notice.sessionId }));
	}
</script>

<div
	role="status"
	aria-live="polite"
	data-testid="side-panel-notices"
	class="pointer-events-none fixed top-[calc(var(--safe-top)+3.5rem)] right-3 z-40 flex w-80 max-w-[calc(100vw-1.5rem)] flex-col gap-2"
>
	{#each sidePanelNotices.messages as notice (`${notice.sessionId}/${notice.tab}`)}
		<SidePanelNotice
			{notice}
			onopen={() => open(notice)}
			ondismiss={() => sidePanelNotices.dismiss(notice.sessionId, notice.tab)}
		/>
	{/each}
</div>
