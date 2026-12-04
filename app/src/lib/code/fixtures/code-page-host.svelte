<script lang="ts">
	import type { Snippet } from 'svelte';
	import { setPlanPanel } from '#lib/teaching/plan-panel.js';
	import CodePage from '../code-page.svelte';

	let controls = $state<Snippet | null>(null);
	setPlanPanel({
		watch: () => () => undefined,
		open: () => undefined,
		setCodeControls: (next) => (controls = next)
	});
</script>

{#if controls}{@render controls()}{/if}
<CodePage id="s1" />
