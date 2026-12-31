<script lang="ts">
	import { ChevronDown, FlaskConical } from '@lucide/svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import DemoFrame from '#lib/jobs/demo-frame.svelte';
	import type { CodeDemoItem } from '#lib/api/client.js';
	import type { CodeDemosController } from './demos.svelte.js';

	let { demos }: { demos: CodeDemosController } = $props();
	const selected = $derived(demos.selected);

	const stateLabel = (demo: CodeDemoItem) =>
		demo.state === 'unchecked' ? 'not checked' : demo.state === 'rejected' ? 'failed check' : '';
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
			<DropdownMenu.Root onOpenChange={(open) => open && demos.chooserOpened()}>
				<DropdownMenu.Trigger>
					{#snippet child({ props })}
						<button
							{...props}
							type="button"
							aria-label="Choose demo"
							data-testid="demo-chooser"
							class="relative flex h-7 min-w-0 items-center gap-1.5 rounded-md px-1.5 text-[13px] font-medium hover:bg-muted"
						>
							<span class="truncate">{selected.title}</span>
							{#if demos.chooserDot}
								<span
									class="size-1.5 shrink-0 rounded-full bg-primary"
									role="status"
									aria-label="A demo failed its check"
									data-testid="chooser-dot"
								></span>
							{/if}
							<ChevronDown class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
						</button>
					{/snippet}
				</DropdownMenu.Trigger>
				<DropdownMenu.Content align="start" class="max-h-80 min-w-56 overflow-y-auto">
					{#each demos.demos as demo (demo.id)}
						<DropdownMenu.Item
							data-testid="demo-choice"
							onSelect={() => demos.select(demo.id)}
							class={demo.id === selected.id ? 'bg-accent' : undefined}
						>
							<span class="min-w-0 flex-1 truncate">{demo.title}</span>
							{#if stateLabel(demo)}
								<span
									class={[
										'shrink-0 text-xs',
										demo.state === 'rejected' ? 'text-destructive' : 'text-muted-foreground'
									]}
								>
									{stateLabel(demo)}
								</span>
							{/if}
						</DropdownMenu.Item>
					{/each}
				</DropdownMenu.Content>
			</DropdownMenu.Root>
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
