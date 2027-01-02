<script lang="ts">
	import { FlaskConical } from '@lucide/svelte';
	import DemoChooser, { type DemoChoice } from '#lib/jobs/demo-chooser.svelte';
	import DemoFrame from '#lib/jobs/demo-frame.svelte';
	import type { CodeDemoItem } from '#lib/api/client.js';
	import type { CodeDemosController } from './demos.svelte.js';

	let { demos }: { demos: CodeDemosController } = $props();
	const selected = $derived(demos.selected);

	const stateLabel = (demo: CodeDemoItem) =>
		demo.state === 'unchecked' ? 'not checked' : demo.state === 'rejected' ? 'failed check' : '';
	const choices = $derived<DemoChoice[]>(
		demos.demos.map((demo) => ({
			id: demo.id,
			title: demo.title,
			note: stateLabel(demo),
			failed: demo.state === 'rejected'
		}))
	);
</script>

<div class="flex h-full min-h-0 flex-col" data-testid="demos-panel">
	{#if !demos.loaded}
		<p class="p-5 text-xs text-muted-foreground">Loading demos…</p>
	{:else if demos.demos.length === 0 || !selected}
		<div class="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
			<FlaskConical class="size-5 text-muted-foreground" aria-hidden="true" />
			<p class="max-w-64 text-xs text-muted-foreground" data-testid="demos-empty">
				Demos your coding agent shows with Verstehen appear here.
			</p>
		</div>
	{:else}
		<div class="flex h-10 shrink-0 items-center gap-2 border-b px-3">
			<DemoChooser
				{choices}
				selectedId={selected.id}
				onselect={(id) => demos.select(id)}
				onopen={() => demos.chooserOpened()}
				dotLabel={demos.chooserDot ? 'A demo failed its check' : undefined}
			/>
		</div>
		{#if selected.state === 'rejected'}
			<p
				class="shrink-0 border-b bg-destructive/10 px-3 py-2 text-xs text-destructive"
				data-testid="demo-failed-check"
			>
				{demos.html === null ? 'This demo failed its check' : 'The latest copy failed its check'}:
				{selected.error}
			</p>
		{:else if selected.state === 'unchecked'}
			<p
				class="shrink-0 border-b px-3 py-2 text-xs text-muted-foreground"
				data-testid="demo-unchecked"
			>
				{demos.html === null
					? 'This demo has not been checked yet'
					: 'The latest copy has not been checked yet'}. It is checked as soon as a window can run
				it.
			</p>
		{/if}
		{#if demos.html !== null}
			<div class="min-h-0 flex-1">
				{#key demos.html}
					<DemoFrame html={demos.html} title={selected.title} fill />
				{/key}
			</div>
		{/if}
	{/if}
</div>
