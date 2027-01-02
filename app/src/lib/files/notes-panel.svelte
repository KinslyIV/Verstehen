<script lang="ts">
	import { tick } from 'svelte';
	import {
		Check,
		FilePlus,
		FolderOpen,
		LoaderCircle,
		NotebookPen,
		FolderTree,
		Sigma,
		Sparkles,
		TriangleAlert,
		Waypoints
	} from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { cn } from '#lib/utils.js';
	import DocumentTabs from './document-tabs.svelte';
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
	let panelWidth = $state(0);
	const narrow = $derived(panelWidth < 560);

	const showTree = $derived(narrow ? (notes.narrowTreeOpen ?? !notes.activePath) : notes.treeOpen);
	let tree = $state<HTMLElement>();
	let documents = $state<DocumentTabs>();
	$effect.pre(() => {
		if (!showTree && tree?.contains(document.activeElement))
			void tick().then(() => documents?.focusActive());
	});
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

<div
	bind:clientWidth={panelWidth}
	class="@container flex h-full min-h-0 flex-col"
	data-testid="notes-panel"
>
	<div
		class="flex shrink-0 flex-wrap items-center gap-0.5 border-b px-1.5 py-0.5 text-muted-foreground coarse:py-1"
		data-testid="notes-toolbar"
	>
		{#if files}
			<Button
				variant={showTree ? 'secondary' : 'ghost'}
				size="icon-sm"
				class="size-7"
				aria-label="Toggle notes folders"
				title={showTree ? 'Hide note folders' : 'Browse note folders'}
				aria-pressed={showTree}
				onclick={() => {
					if (narrow) notes.narrowTreeOpen = !showTree;
					else notes.treeOpen = !notes.treeOpen;
				}}
			>
				<FolderTree aria-hidden="true" />
			</Button>
		{/if}
		<Button
			variant="ghost"
			size="sm"
			title="New note"
			class="h-7 px-2 text-[13px]"
			disabled={notes.busy}
			onclick={() => void notes.newNote((path) => files?.refreshParent(path))}
		>
			<FilePlus aria-hidden="true" /><span class={draft && '@max-sm:sr-only'}>New</span>
		</Button>
		<Button
			variant="ghost"
			size="sm"
			title="Open note"
			class="h-7 px-2 text-[13px]"
			disabled={notes.busy}
			onclick={() => void notes.openNote()}
		>
			<FolderOpen aria-hidden="true" /><span class={draft && '@max-sm:sr-only'}>Open</span>
		</Button>
		<span class="ml-auto px-1 text-xs text-muted-foreground" data-testid="note-save-status">
			{saveLabel}
		</span>
		{#if draft?.status === 'ready'}
			<Button
				variant="ghost"
				size="sm"
				class="h-7 px-2 text-[13px]"
				title="Insert a math symbol (Ctrl+Shift+M)"
				aria-keyshortcuts="Control+Shift+M"
				onclick={openMathPicker}
			>
				<Sigma aria-hidden="true" /><span class="@max-sm:sr-only">Symbol</span>
			</Button>
			<Button
				variant="ghost"
				size="sm"
				class="h-7 px-2 text-[13px]"
				title="Write or edit with AI (Ctrl+Shift+K)"
				aria-keyshortcuts="Control+Shift+K"
				onclick={openAi}
			>
				<Sparkles aria-hidden="true" /><span class="@max-sm:sr-only">AI</span>
			</Button>
			<Button
				variant="ghost"
				size="sm"
				class="h-7 px-2 text-[13px]"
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
	<div class="flex min-h-0 flex-1 @max-[560px]:flex-col">
		{#if files && showTree}
			<aside
				bind:this={tree}
				class="shrink-0 overflow-auto bg-sidebar/60 @max-[560px]:max-h-[45%] @max-[560px]:border-b @min-[560px]:w-[clamp(12rem,26%,17rem)] @min-[560px]:border-r"
			>
				<NotesTree {files} {notes} />
			</aside>
		{/if}
		<div class="flex min-h-0 min-w-0 flex-1 flex-col">
			{#if notes.notes.length}
				<DocumentTabs
					bind:this={documents}
					kind="note"
					tabs={notes.notes}
					activePath={notes.activePath}
					onactivate={(path) => void notes.activate(path)}
					onclose={(path) => void notes.close(path)}
				/>
			{/if}
			{#if notes.loaded && !notes.notes.length}
				<div
					class="flex min-h-0 flex-1 flex-col items-center justify-center-safe gap-3 overflow-auto p-5 text-center"
					data-testid="notes-empty"
				>
					<NotebookPen class="size-6 text-muted-foreground" aria-hidden="true" />
					<p class="max-w-xs text-sm text-muted-foreground">
						Write notes in Markdown files on this computer. Use Extract to add a note to your
						knowledge graph.
					</p>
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
