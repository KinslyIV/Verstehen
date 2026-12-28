<script lang="ts">
	import { onDestroy, type Snippet } from 'svelte';
	import { SessionController } from '#lib/session/controller.svelte.js';
	import { setPlanPanel } from '#lib/teaching/plan-panel.js';
	import CodePage from '../code-page.svelte';

	let controls = $state<Snippet | null>(null);
	const controller = new SessionController('s1');
	controller.record = {
		id: 's1',
		kind: 'code',
		entries: [],
		side_segments: { by_entry: {}, entry_points: {}, current: null },
		coverage: null
	} as never;
	onDestroy(() => controller.dispose());
	setPlanPanel({
		watch: () => () => undefined,
		open: () => undefined,
		setCodeControls: (next) => (controls = next)
	});
</script>

{#if controls}{@render controls()}{/if}
<CodePage {controller} />
