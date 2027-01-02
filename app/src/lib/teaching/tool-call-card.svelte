<script lang="ts">
	import { untrack } from 'svelte';
	import { parseJson } from '#lib/questions/question-core.js';
	import { plugins } from '#lib/plugins/plugins.svelte.js';
	import { mountSurface } from '#lib/plugins/surface.js';
	import type { ToolRenderer } from '#lib/plugins/types.js';
	import { ChevronRight, Wrench } from '@lucide/svelte';
	import type { ToolResult } from '#lib/api/client.js';

	let {
		name,
		args,
		result,
		stopped,
		sessionId = '',
		toolCallId = ''
	}: {
		name: string;
		args: unknown;
		result?: ToolResult;
		stopped: boolean;
		sessionId?: string;
		toolCallId?: string;
	} = $props();
	/** A card born without its result sees it arrive; one born with it comes from the saved lesson. */
	const startedPending = untrack(() => !result);
	const arrived = $derived(startedPending && Boolean(result));
	const input = $derived(typeof args === 'string' ? args : JSON.stringify(args, null, 2));
	const status = $derived(
		!result ? (stopped ? 'Stopped' : 'Running…') : result.is_error ? 'Failed' : 'Done'
	);
	/** Compared by content: a session refresh brings equal values in new objects. */
	const toolState = $derived(
		JSON.stringify({
			input: parseJson(args),
			stopped,
			result: result && {
				text: result.text,
				details: result.details,
				isError: result.is_error
			}
		})
	);
	const renderer = $derived(plugins.toolRenderer(name));
	let failed = $state.raw<ToolRenderer>();
	let target = $state<HTMLElement>();
	$effect(() => {
		const current = renderer;
		const container = target;
		if (!container || !current || current === failed) return;
		const tool = JSON.parse(toolState);
		return mountSurface(
			container,
			(child, signal) =>
				current.mount(child, {
					...tool,
					signal,
					sessionId: untrack(() => sessionId),
					toolCallId: untrack(() => toolCallId),
					arrived: untrack(() => arrived)
				}),
			(message) => {
				console.error('Tool renderer failed', message);
				failed = current;
			}
		);
	});
</script>

{#if renderer && renderer !== failed}
	<div bind:this={target} data-testid="plugin-tool-card"></div>
{:else}
	<details data-testid="tool-call-card" class="group overflow-hidden rounded-xl border bg-card">
		<summary
			class="flex cursor-pointer list-none items-center gap-2 p-3 text-xs font-medium text-muted-foreground group-open:border-b hover:bg-accent/40 [&::-webkit-details-marker]:hidden"
		>
			<Wrench class="size-4 shrink-0" />
			<span data-testid="tool-call-name" class="font-mono">{name}</span>
			<span class="ml-auto font-normal">{status}</span>
			<ChevronRight class="size-3 shrink-0 group-open:rotate-90" />
		</summary>
		<div class="divide-y text-sm">
			<div class="px-3 py-2">
				<p class="mb-1 text-xs font-medium text-muted-foreground">Input</p>
				<pre
					data-testid="tool-call-input"
					class="text-xs wrap-anywhere whitespace-pre-wrap">{input}</pre>
			</div>
			{#if result}
				<div class="px-3 py-2">
					<p class="mb-1 text-xs font-medium text-muted-foreground">
						{result.is_error ? 'Error' : 'Result'}
					</p>
					<pre
						data-testid="tool-call-result"
						class="text-xs wrap-anywhere whitespace-pre-wrap">{result.text}</pre>
				</div>
			{/if}
		</div>
	</details>
{/if}
