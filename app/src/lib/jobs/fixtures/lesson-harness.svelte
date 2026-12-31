<script lang="ts">
	import type { Entry } from '#lib/api/client.js';
	import LessonDemosPanel from '../lesson-demos-panel.svelte';
	import MarkerCard from '../marker-card.svelte';
	import type { LessonDemos } from '../lesson-demos.svelte.js';

	let {
		demos,
		entries,
		open,
		visible,
		main = false
	}: {
		demos: LessonDemos;
		entries: Entry[];
		open: boolean;
		visible: boolean;
		/** The tab is shown in the main pane, which hides the conversation, instead of beside it. */
		main?: boolean;
	} = $props();

	/** Plays the layout's part: tells the lesson where its Demos tab stands. */
	$effect(() => demos.setView(open, visible));
	const item = $derived(demos.tabItem);
</script>

<div style="display:flex;height:600px;width:900px" data-testid="harness">
	<div
		data-slot="message-scroller-viewport"
		style="width:500px;height:600px;overflow-y:auto"
		style:display={main ? 'none' : null}
		data-testid="harness-viewport"
	>
		{#each entries as entry (entry.entry_id)}
			<div data-slot="message-scroller-item">
				<MarkerCard {entry} inverted={false} oninvert={() => {}} lesson={demos} />
			</div>
		{/each}
	</div>
	{#if main}
		<div style="width:900px;height:600px" data-testid="harness-main">
			<LessonDemosPanel
				{demos}
				active={visible}
				inverted={false}
				oninvert={() => {}}
				onsenderror={() => {}}
			/>
		</div>
	{:else if open}
		<div style="width:400px;height:600px" data-testid="harness-panel">
			<LessonDemosPanel
				{demos}
				active={visible}
				inverted={false}
				oninvert={() => {}}
				onsenderror={() => {}}
			/>
		</div>
	{/if}
</div>
{#if item}<span hidden data-testid="harness-tab-item">{item.id}</span>{/if}
