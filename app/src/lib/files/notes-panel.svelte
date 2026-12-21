<script lang="ts">
	import {
		Check,
		FilePlus,
		FolderOpen,
		LoaderCircle,
		NotebookPen,
		PanelLeft,
		Sigma,
		Sparkles,
		TriangleAlert,
		Waypoints,
		X
	} from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { cn } from '#lib/utils.js';
	import MathPicker from './math-picker.svelte';
	import NoteAiPopover from './note-ai-popover.svelte';
	import type { NoteSelection } from './note-edits.js';
	import NoteEditor from './note-editor.svelte';
	import { NOTES_COLLECTION_CHANGED, type SessionNotesController } from './notes.svelte.js';
	import NotesTree from './notes-tree.svelte';
	import type { SessionFilesController } from './store.svelte.js';

	let {
		notes,
		files,
		canIncludeLesson
	}: {
		notes: SessionNotesController;
		/** Lists the notes folders; absent where session files are unavailable. */
		files?: SessionFilesController;
		/** Whether AI edits may read the lesson; Code sessions have none. */
		canIncludeLesson: boolean;
	} = $props();
	const draft = $derived(notes.loaded ? notes.active : undefined);
	const activeNote = $derived(notes.notes.find((note) => note.path === notes.activePath));
	const saveLabel = $derived(
		!draft || draft.status !== 'ready'
			? ''
			: draft.conflict
				? 'Not saved'
				: draft.saving
					? 'Saving…'
					: draft.dirty
						? 'Unsaved'
						: 'Saved'
	);
	let editor = $state<NoteEditor>();
	const editorKey = $derived(draft ? `${draft.path}\0${draft.revision}` : undefined);
	let mathPickerKey = $state<string>();
	const mathPickerOpen = $derived(!!editorKey && mathPickerKey === editorKey);
	let aiTarget = $state.raw<NoteSelection>();

	function openMathPicker() {
		aiTarget = undefined;
		mathPickerKey = editorKey;
	}

	/** Starts an edit of the current selection, replacing any edit that is still open. */
	function openAi() {
		const target = editor?.captureSelection();
		if (!target) return;
		mathPickerKey = undefined;
		aiTarget = target;
	}

	function closeAi() {
		aiTarget = undefined;
		editor?.focus();
	}

	function acceptAi(text: string): boolean {
		const applied = !!aiTarget && !!editor?.applyEdit(aiTarget, text);
		if (applied) aiTarget = undefined;
		return applied;
	}

	$effect(() => {
		void notes.load();
		void files?.refresh();
		const refresh = () => void files?.refresh();
		const events = [
			NOTES_COLLECTION_CHANGED,
			'verstehen:folder-files-changed',
			'verstehen:graph-changed'
		];
		for (const event of events) window.addEventListener(event, refresh);
		return () => {
			for (const event of events) window.removeEventListener(event, refresh);
		};
	});

	$effect(() => {
		const [note, mounted] = [draft, editor];
		if (!note || !mounted) return;
		note.insertInEditor = (src) => mounted.insertImage(src);
		return () => (note.insertInEditor = undefined);
	});
</script>

{#snippet pickButtons(variant: 'ghost' | 'outline', size: 'xs' | 'sm')}
	<Button {variant} {size} disabled={notes.busy} onclick={() => void notes.newNote()}>
		<FilePlus aria-hidden="true" />{variant === 'ghost' ? 'New' : 'New note'}
	</Button>
	<Button {variant} {size} disabled={notes.busy} onclick={() => void notes.openNote()}>
		<FolderOpen aria-hidden="true" />{variant === 'ghost' ? 'Open' : 'Open note'}
	</Button>
{/snippet}

<div class="flex h-full min-h-0 flex-col" data-testid="notes-panel">
	<div class="@container flex shrink-0 items-center gap-1 border-b px-2 py-1">
		{#if files}
			<Button
				variant="ghost"
				size="icon-xs"
				aria-label="Toggle notes folders"
				aria-pressed={notes.treeOpen}
				onclick={() => (notes.treeOpen = !notes.treeOpen)}
			>
				<PanelLeft aria-hidden="true" />
			</Button>
		{/if}
		{@render pickButtons('ghost', 'xs')}
		<span
			class="ml-auto truncate px-1 text-xs text-muted-foreground"
			data-testid="note-save-status"
		>
			{saveLabel}
		</span>
		{#if draft?.status === 'ready'}
			<Button
				variant="ghost"
				size="xs"
				title="Insert a math symbol (Ctrl+Shift+M)"
				aria-keyshortcuts="Control+Shift+M"
				onclick={openMathPicker}
			>
				<Sigma aria-hidden="true" /><span class="@max-sm:sr-only">Symbol</span>
			</Button>
			<Button
				variant="ghost"
				size="xs"
				title="Write or edit with AI (Ctrl+Shift+K)"
				aria-keyshortcuts="Control+Shift+K"
				onclick={openAi}
			>
				<Sparkles aria-hidden="true" /><span class="@max-sm:sr-only">AI</span>
			</Button>
			<Button
				variant="ghost"
				size="xs"
				title="Extract this note's saved text into the knowledge graph"
				disabled={notes.extract?.status === 'running' || draft.conflict}
				onclick={() => void notes.extractActive()}
			>
				{#if notes.extract?.status === 'running'}<LoaderCircle
						class="animate-spin"
						aria-hidden="true"
					/>{:else}<Waypoints aria-hidden="true" />{/if}<span class="@max-sm:sr-only">Extract</span>
			</Button>
		{/if}
	</div>
	{#if notes.error}
		<p
			role="alert"
			class="shrink-0 border-b bg-destructive/10 px-3 py-1.5 text-xs text-destructive"
		>
			{notes.error}
		</p>
	{/if}
	{#if draft?.conflict}
		<div
			role="alert"
			class="flex shrink-0 flex-wrap items-center gap-2 border-b bg-destructive/10 px-3 py-1.5 text-xs"
			data-testid="note-conflict"
		>
			<TriangleAlert class="size-3.5 shrink-0 text-destructive" aria-hidden="true" />
			<span class="min-w-0 flex-1">This note changed on disk. Your edits are not saved.</span>
			<Button variant="outline" size="xs" onclick={() => void draft.load()}>
				Reload from disk
			</Button>
			<Button variant="outline" size="xs" onclick={() => void draft.keepMine()}>Keep mine</Button>
		</div>
	{:else if draft?.error && draft.status === 'ready'}
		<p
			role="alert"
			class="shrink-0 border-b bg-destructive/10 px-3 py-1.5 text-xs text-destructive"
		>
			{draft.error}
			{#if draft.dirty}
				<Button variant="outline" size="xs" onclick={() => void draft.load()}>
					Reload from disk
				</Button>
			{/if}
		</p>
	{/if}
	{#if notes.extract && notes.extract.status !== 'running'}
		<div
			role="status"
			class={cn(
				'flex shrink-0 items-center gap-2 border-b px-3 py-1.5 text-xs',
				notes.extract.status === 'failed' ? 'bg-destructive/10 text-destructive' : 'bg-muted/50'
			)}
			data-testid="note-extract-result"
		>
			{#if notes.extract.status === 'done'}<Check
					class="size-3.5 shrink-0"
					aria-hidden="true"
				/>{/if}
			<span class="min-w-0 flex-1">{notes.extract.message}</span>
			<Button variant="ghost" size="xs" onclick={() => notes.dismissExtract()}>Dismiss</Button>
		</div>
	{/if}
	<div class="@container flex min-h-0 flex-1">
		{#if files && notes.treeOpen}
			<aside class="w-36 shrink-0 overflow-y-auto border-r @sm:w-48">
				<NotesTree {files} {notes} />
			</aside>
		{/if}
		<div class="flex min-w-0 flex-1 flex-col">
			{#if notes.notes.length}
				<div
					role="tablist"
					aria-label="Open notes"
					class="flex shrink-0 overflow-x-auto border-b"
					data-testid="note-tabs"
				>
					{#each notes.notes as note (note.path)}
						<div
							class={cn(
								'flex shrink-0 items-center border-r text-xs',
								note.path === notes.activePath
									? 'bg-background'
									: 'bg-muted/30 text-muted-foreground'
							)}
						>
							<button
								type="button"
								role="tab"
								aria-selected={note.path === notes.activePath}
								title={note.path}
								class={cn('max-w-48 truncate py-1 pr-1 pl-2.5', !note.exists && 'line-through')}
								onclick={() => void notes.activate(note.path)}
							>
								{note.name}
							</button>
							<button
								type="button"
								class="mr-1 rounded-sm p-1 hover:bg-accent"
								aria-label="Close {note.name}"
								onclick={() => void notes.close(note.path)}
							>
								<X class="size-3" aria-hidden="true" />
							</button>
						</div>
					{/each}
				</div>
			{/if}
			{#if notes.loaded && !notes.notes.length}
				<div
					class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
					data-testid="notes-empty"
				>
					<NotebookPen class="size-6 text-muted-foreground" aria-hidden="true" />
					<p class="max-w-xs text-sm text-muted-foreground">
						Write notes in Markdown files on this computer. Your tutor doesn't read them; use
						Extract to add a note to your knowledge graph.
					</p>
					<div class="flex flex-wrap justify-center gap-2">
						{@render pickButtons('outline', 'sm')}
					</div>
				</div>
			{:else if draft}
				<section class="relative min-h-0 flex-1" aria-label="Note">
					{#if draft.status === 'loading'}
						<p class="flex items-center gap-2 p-5 text-xs text-muted-foreground">
							<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Loading…
						</p>
					{:else if draft.status === 'error'}
						<p
							role="alert"
							class="flex h-full items-center justify-center p-6 text-center text-sm text-muted-foreground"
							data-testid="note-error"
						>
							{activeNote && !activeNote.exists ? 'This note is no longer on disk.' : draft.error}
						</p>
					{:else}
						{#key editorKey}
							<NoteEditor
								bind:this={editor}
								path={draft.path}
								text={draft.text}
								onchange={(markdown) => draft.edit(markdown)}
								onerror={(message) => (draft.error = message)}
								onmathpicker={openMathPicker}
								onai={openAi}
								onteardown={() => (aiTarget = undefined)}
							/>
						{/key}
						{#if mathPickerOpen}
							<MathPicker
								oninsert={(symbol) => {
									mathPickerKey = undefined;
									editor?.insertMath(symbol.latex);
								}}
								oncancel={() => {
									mathPickerKey = undefined;
									editor?.focus();
								}}
								onleave={() => (mathPickerKey = undefined)}
							/>
						{/if}
						{#if aiTarget}
							{#key aiTarget}
								<NoteAiPopover
									sessionId={notes.sessionId}
									ownerKind={notes.owner.kind}
									path={draft.path}
									source={aiTarget}
									{canIncludeLesson}
									onaccept={acceptAi}
									onclose={closeAi}
								/>
							{/key}
						{/if}
					{/if}
				</section>
			{/if}
		</div>
	</div>
</div>
