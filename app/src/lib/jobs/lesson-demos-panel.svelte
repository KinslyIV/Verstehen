<script lang="ts">
	import DemoChooser from './demo-chooser.svelte';
	import DemoControls from './demo-controls.svelte';
	import DemoFrame from './demo-frame.svelte';
	import type { LessonDemos } from './lesson-demos.svelte.js';

	let {
		demos,
		active,
		inverted,
		oninvert,
		onsenderror
	}: {
		demos: LessonDemos;
		/** The tab is in front; its frame exists only then. */
		active: boolean;
		inverted: boolean;
		oninvert: (value: boolean) => void;
		onsenderror?: (text: string) => void;
	} = $props();
	const selected = $derived(demos.selected);
	let dialog = $state<HTMLDialogElement>();
	let zoomed = $state(false);

	$effect(() => {
		if (active) demos.hold();
		else if (zoomed) dialog?.close();
	});

	function toggleZoom() {
		if (!dialog) return;
		if (zoomed) return dialog.close();
		zoomed = true;
		dialog.showModal();
	}
</script>

<div class="flex h-full min-h-0 flex-col" data-testid="lesson-demos-panel">
	{#if selected}
		<div class="flex h-10 shrink-0 items-center gap-2 border-b px-3">
			<DemoChooser
				choices={demos.list}
				selectedId={selected.id}
				onselect={(id) => demos.select(id)}
			/>
		</div>
		<dialog
			bind:this={dialog}
			aria-label={selected.title}
			onclose={() => (zoomed = false)}
			onclick={(event) => event.target === dialog && dialog?.close()}
			class="static m-0 block min-h-0 w-full max-w-none flex-1 bg-transparent p-0 text-inherit backdrop:bg-black/60 open:fixed open:inset-0 open:m-auto open:h-[calc(100dvh-1rem)] open:w-[min(calc(100vw-1rem),80rem)] open:flex-none open:overflow-hidden open:rounded-xl"
		>
			<div
				class={[
					'flex h-full min-h-0 flex-col bg-card text-card-foreground',
					zoomed && 'rounded-xl border'
				]}
			>
				<div class="flex h-9 shrink-0 items-center justify-between gap-2 border-b px-3">
					<span class="truncate text-xs font-medium tracking-wide text-muted-foreground uppercase">
						Interactive demo
					</span>
					<DemoControls
						title={selected.title}
						html={selected.html}
						{inverted}
						{oninvert}
						{zoomed}
						ontogglezoom={toggleZoom}
					/>
				</div>
				<div class="min-h-0 flex-1" data-testid="lesson-demo-area">
					{#if active}
						{#key selected.id}
							<DemoFrame
								html={selected.html}
								title={selected.title}
								{inverted}
								fill
								onescape={() => dialog?.close()}
								{onsenderror}
							/>
						{/key}
					{/if}
				</div>
			</div>
		</dialog>
	{/if}
</div>
