<script lang="ts">
	import { tick } from 'svelte';
	import DemoChooser from './demo-chooser.svelte';
	import DemoControls from './demo-controls.svelte';
	import DemoSlot from './demo-slot.svelte';
	import type { LessonDemos } from './lesson-demos.svelte.js';

	let {
		demos,
		active,
		inverted,
		oninvert,
		onsenderror
	}: {
		demos: LessonDemos;
		/** The tab is in front; its frame is placed only then. */
		active: boolean;
		inverted: boolean;
		oninvert: (value: boolean) => void;
		onsenderror?: (text: string) => void;
	} = $props();
	const item = $derived(demos.tabItem);
	let dialog = $state<HTMLDialogElement>();
	let zoomed = $state(false);

	$effect(() => {
		if (active) demos.hold();
		else if (zoomed) dialog?.close();
	});
	$effect(() => {
		if (!item && zoomed) dialog?.close();
	});
	$effect(() => {
		const wanted = demos.pendingFocus;
		if (!active || !dialog || !item || wanted?.side !== 'panel' || wanted.id !== item.id) return;
		demos.pendingFocus = null;
		void tick().then(() =>
			dialog
				?.querySelector<HTMLElement>('[data-testid="demo-move-back-to-conversation"]')
				?.focus({ preventScroll: true })
		);
	});

	function toggleZoom() {
		if (!dialog) return;
		if (zoomed) return dialog.close();
		zoomed = true;
		dialog.showModal();
	}

	function moveBack(keyboard: boolean) {
		if (zoomed) dialog?.close();
		if (item) demos.moveBack(item.id, keyboard);
	}
</script>

<div class="flex h-full min-h-0 flex-col" data-testid="lesson-demos-panel">
	<div class="flex h-10 shrink-0 items-center gap-2 border-b px-3">
		<DemoChooser
			choices={demos.list}
			selectedId={item?.id ?? ''}
			onselect={(id) => demos.choose(id)}
			placeholder="Choose a demo"
		/>
	</div>
	{#if item}
		<dialog
			bind:this={dialog}
			aria-label={item.title}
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
						title={item.title}
						html={item.html}
						{inverted}
						{oninvert}
						{zoomed}
						ontogglezoom={toggleZoom}
						onmoveback={moveBack}
					/>
				</div>
				{#if active}
					{#key item.id}
						<DemoSlot
							frames={demos.frames}
							id={item.id}
							place="panel"
							html={item.html}
							title={item.title}
							{inverted}
							onescape={() => dialog?.close()}
							{onsenderror}
						/>
					{/key}
				{:else}
					<div class="min-h-0 flex-1" data-testid="lesson-demo-area"></div>
				{/if}
			</div>
		</dialog>
	{:else}
		<p class="p-5 text-xs text-muted-foreground" data-testid="lesson-demos-empty">
			Choose a demo to show it here, or press Move to panel on one in the conversation.
		</p>
	{/if}
</div>
