<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import 'katex/dist/katex.min.css';
	import '#lib/markdown/markdown.css';
	import { LoaderCircle, Sparkles, Square } from '@lucide/svelte';
	import { onDestroy, setContext, untrack } from 'svelte';
	import {
		NOTE_IMAGE_PREFIX,
		noteImageUrl,
		streamNoteEdit,
		type NoteEditInput
	} from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import Nodes from '#lib/markdown/nodes.svelte';
	import { parseDocumentMarkdown } from '#lib/markdown/pipeline.js';
	import { streamingContextKey } from '#lib/markdown/streaming-context.js';
	import { cn } from '#lib/utils.js';
	import { blockMarkdown, isRemoteSrc, type NoteSelection } from './note-edits.js';

	type Slot = NonNullable<NoteEditInput['slot']>;

	let {
		sessionId,
		ownerKind = 'session',
		path,
		source,
		canIncludeLesson,
		onaccept,
		onclose
	}: {
		sessionId: string;
		ownerKind?: 'session' | 'folder';
		path: string;
		source: NoteSelection;
		canIncludeLesson: boolean;
		/** Applies the text to the note; false when the note changed since the popover opened. */
		onaccept: (text: string) => boolean;
		onclose: () => void;
	} = $props();

	let instruction = $state('');
	let slot = $state<Slot>('cheap');
	let includeLesson = $state(false);
	let raw = $state(false);
	let result = $state('');
	/** The finished exchanges of this edit, replayed so a refinement builds on the last result. */
	let turns = $state.raw<{ instruction: string; result: string }[]>([]);
	let running = $state.raw<AbortController>();
	let error = $state<string>();
	let promptBox = $state<HTMLTextAreaElement>();

	const streaming = $derived(!!running);
	const preview = $derived(
		parseDocumentMarkdown(
			source.inCode ? blockMarkdown(source.language, result) : result,
			NOTE_IMAGE_PREFIX,
			(src) => (isRemoteSrc(src) ? null : noteImageUrl(path, src)),
			{ streaming }
		)
	);
	setContext(streamingContextKey, () => streaming);

	async function submit() {
		const request = instruction.trim();
		if (!request || running) return;
		const controller = new AbortController();
		const previous = result;
		let finished = false;
		running = controller;
		promptBox?.focus();
		error = undefined;
		result = '';
		const failed = (message: string) => {
			error = message;
			result = previous;
		};
		try {
			await streamNoteEdit(
				{
					...(ownerKind === 'folder' ? { folder_id: sessionId } : { session_id: sessionId }),
					instruction: request,
					before: source.before,
					selection: source.selection,
					after: source.after,
					in_code: source.inCode,
					turns,
					slot,
					include_lesson: canIncludeLesson && includeLesson
				},
				(event) => {
					if (controller.signal.aborted) return;
					if (event.type === 'error') failed(event.error ?? 'The edit failed.');
					else result = event.text ?? '';
					finished = event.type !== 'text';
				},
				controller.signal
			);
			if (!finished) failed('The connection closed before the edit finished.');
		} catch (cause) {
			if (!controller.signal.aborted)
				failed(cause instanceof Error ? cause.message : String(cause));
			else if (!result.trim()) result = previous;
		}
		running = undefined;
		window.dispatchEvent(new CustomEvent('verstehen:note-edit-finished', { detail: sessionId }));
		if (error || result === previous) return;
		turns = [...turns, { instruction: request, result }];
		instruction = '';
	}

	function stop() {
		running?.abort(ABORTED);
		promptBox?.focus();
	}

	function accept() {
		if (!onaccept(result))
			error = 'The note changed while this edit was open. Copy the text from Raw, or start again.';
	}

	function onkeydown(event: KeyboardEvent) {
		if (event.key !== 'Escape' || event.isComposing) return;
		event.preventDefault();
		event.stopPropagation();
		if (running) stop();
		else onclose();
	}

	function onpromptkeydown(event: KeyboardEvent) {
		if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
		event.preventDefault();
		void submit();
	}

	onDestroy(() => untrack(() => running)?.abort(ABORTED));
</script>

{#snippet toggle(label: string, pressed: boolean, onclick: () => void)}
	<button
		type="button"
		aria-pressed={pressed}
		disabled={streaming}
		class={cn(
			'rounded-sm px-2 py-0.5 text-xs transition-colors disabled:opacity-50',
			pressed ? 'bg-accent text-foreground' : 'text-muted-foreground hover:text-foreground'
		)}
		{onclick}
	>
		{label}
	</button>
{/snippet}

<div
	role="dialog"
	aria-label="Edit with AI"
	tabindex="-1"
	class="absolute inset-x-2 bottom-2 z-20 mx-auto flex max-h-[min(32rem,calc(100%-1rem))] max-w-2xl flex-col overflow-hidden rounded-md border bg-popover text-popover-foreground shadow-lg"
	data-testid="note-ai-popover"
	{onkeydown}
>
	<p class="flex shrink-0 items-center gap-1.5 border-b px-3 py-1.5 text-xs text-muted-foreground">
		<Sparkles class="size-3.5 shrink-0" aria-hidden="true" />
		<span class="truncate" data-testid="note-ai-target">
			{#if source.selection}Replace “{source.selection}”{:else}Insert at the cursor{/if}
		</span>
	</p>
	{#if result || streaming}
		<div
			class="min-h-0 flex-1 overflow-y-auto border-b px-3 py-2"
			aria-busy={streaming}
			data-testid="note-ai-result"
		>
			{#if !result}
				<p class="flex items-center gap-2 text-xs text-muted-foreground">
					<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Writing…
				</p>
			{:else if raw}
				<pre
					class="font-mono text-xs leading-5 whitespace-pre-wrap"
					data-testid="note-ai-raw">{result}</pre>
			{:else}
				<div class="markdown min-w-0 text-sm leading-6"><Nodes nodes={preview.children} /></div>
			{/if}
		</div>
	{/if}
	{#if error}
		<p
			role="alert"
			class="shrink-0 border-b bg-destructive/10 px-3 py-1.5 text-xs text-destructive"
		>
			{error}
		</p>
	{/if}
	<textarea
		{@attach (box) => box.focus()}
		bind:this={promptBox}
		bind:value={instruction}
		rows="1"
		aria-label="Instruction"
		placeholder={turns.length
			? 'Refine: shorter, add an example…'
			: source.selection
				? 'How should this change?'
				: 'What should be written here?'}
		class="field-sizing-content max-h-32 min-h-9 shrink-0 resize-none bg-transparent px-3 py-2 text-sm outline-none placeholder:text-muted-foreground"
		onkeydown={onpromptkeydown}></textarea>
	<div class="flex shrink-0 flex-wrap items-center gap-2 px-2 pb-2">
		<div
			role="group"
			aria-label="Model"
			class="flex items-center gap-0.5 rounded-md border bg-background p-0.5"
		>
			{@render toggle('Cheap', slot === 'cheap', () => (slot = 'cheap'))}
			{@render toggle('Main', slot === 'main', () => (slot = 'main'))}
		</div>
		{#if canIncludeLesson}
			{@render toggle('Include lesson', includeLesson, () => (includeLesson = !includeLesson))}
		{/if}
		{#if result}
			<button
				type="button"
				aria-pressed={raw}
				class={cn(
					'rounded-sm px-2 py-0.5 text-xs transition-colors',
					raw ? 'bg-accent text-foreground' : 'text-muted-foreground hover:text-foreground'
				)}
				onclick={() => (raw = !raw)}
			>
				Raw
			</button>
		{/if}
		<div class="ml-auto flex items-center gap-1">
			{#if streaming}
				<Button
					variant="outline"
					size="xs"
					class="text-destructive hover:text-destructive"
					onclick={stop}
				>
					<Square aria-hidden="true" />Stop
				</Button>
			{:else}
				<Button variant="ghost" size="xs" onclick={onclose}>Discard</Button>
				<Button
					variant={result ? 'outline' : 'default'}
					size="xs"
					disabled={!instruction.trim()}
					onclick={() => void submit()}
				>
					{turns.length ? 'Refine' : 'Write'}
				</Button>
				{#if result}<Button size="xs" onclick={accept}>Accept</Button>{/if}
			{/if}
		</div>
	</div>
</div>
