<script lang="ts">
	import { onDestroy, untrack } from 'svelte';
	import { beforeNavigate } from '$app/navigation';
	import {
		CalendarDays,
		ChevronDown,
		FileText,
		Layers,
		List,
		LoaderCircle,
		Network,
		Pencil,
		Plus,
		Sparkles,
		Target
	} from '@lucide/svelte';
	import type { SyllabusBlock } from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import FolderInstructionsDialog from '#lib/components/folder-instructions-dialog.svelte';
	import SetupDialog from '#lib/components/setup-dialog.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { SessionNotesController } from '#lib/files/notes.svelte.js';
	import { SessionFilesController } from '#lib/files/store.svelte.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { getPlanPanel } from '#lib/teaching/plan-panel.js';
	import { cn } from '#lib/utils.js';
	import BlockDetail from './block-detail.svelte';
	import BlockEditorDialog from './block-editor-dialog.svelte';
	import ConceptPickerDialog from './concept-picker-dialog.svelte';
	import SessionPickerDialog from './session-picker-dialog.svelte';
	import SyllabusDag from './syllabus-dag.svelte';
	import SyllabusList from './syllabus-list.svelte';
	import SyllabusMetaDialog from './syllabus-meta-dialog.svelte';
	import { SyllabusState } from './syllabus-state.svelte.js';
	import {
		blockCoverageMap,
		examCountdown,
		syllabusProgress,
		TEACHING_STYLE_META,
		toSaveBlock,
		type TeachingStyle
	} from './syllabus.js';

	let { folderId }: { folderId: string } = $props();

	const syllabusState = new SyllabusState(untrack(() => folderId));
	const planPanel = getPlanPanel();
	let viewMode = $state<'graph' | 'list'>(layout.tier === 'phone' ? 'list' : 'graph');
	let metaDialog = $state<'create' | 'edit' | null>(null);
	let blockDialog = $state<'create' | 'edit' | null>(null);
	let conceptPickerOpen = $state(false);
	let sessionPickerOpen = $state(false);
	let instructionsDialogOpen = $state(false);
	let descriptionOpen = $state(false);
	let togglingStyle = $state(false);
	let navigations = 0;

	beforeNavigate(() => void navigations++);
	$effect(() => syllabusState.selectFolder(folderId));
	$effect(() => {
		planPanel?.setFolderName?.(syllabusState.resolvedFolderName);
	});
	$effect(() => {
		if (clientMode() === 'remote' || !folderId) return;
		const files = new SessionFilesController(folderId, { kind: 'folder' });
		const notes = new SessionNotesController(folderId, { kind: 'folder' });
		const unwatch = planPanel?.watchFolder?.(files, notes);
		return () => {
			unwatch?.();
			files.dispose();
			notes.dispose();
		};
	});
	onDestroy(() => {
		planPanel?.setFolderName?.(undefined);
		syllabusState.dispose();
	});

	const syllabus = $derived(syllabusState.syllabus);
	const blocks = $derived(syllabus?.blocks ?? []);
	const teachingStyle = $derived<TeachingStyle>(syllabus?.teaching_style ?? 'first_principles');
	const progress = $derived(syllabusProgress(blocks));
	const countdown = $derived(examCountdown(syllabus?.exam_date));
	const coverageByBlock = $derived(blockCoverageMap(syllabus?.coverage));
	const selectedBlock = $derived(syllabusState.selectedBlock);
	const selectedCoverage = $derived(
		selectedBlock ? coverageByBlock.get(selectedBlock.id) : undefined
	);

	function launchBlock(kind: 'teach' | 'practice', objective?: string) {
		if (!selectedBlock) return;
		const started = navigations;
		void syllabusState.launch(selectedBlock.id, kind, objective, () => navigations === started);
	}

	async function openConceptPicker() {
		const targetFolder = folderId;
		await syllabusState.loadPickerData();
		if (folderId === targetFolder) conceptPickerOpen = true;
	}

	async function openSessionPicker() {
		const targetFolder = folderId;
		await syllabusState.loadPickerData();
		if (folderId === targetFolder) sessionPickerOpen = true;
	}

	async function toggleTeachingStyle() {
		if (togglingStyle || !syllabus) return;
		togglingStyle = true;
		try {
			const next: TeachingStyle =
				teachingStyle === 'problem_first' ? 'first_principles' : 'problem_first';
			await syllabusState.setTeachingStyle(next);
		} finally {
			togglingStyle = false;
		}
	}

	async function saveMeta(meta: {
		title: string;
		description: string | null;
		exam_date: string | null;
		teaching_style: TeachingStyle;
	}): Promise<boolean> {
		if (metaDialog === 'create' || !syllabus) {
			return syllabusState.saveSyllabus({ ...meta, blocks: [] });
		}
		return syllabusState.saveSyllabus({
			...meta,
			blocks: blocks.map(toSaveBlock)
		});
	}

	async function saveBlock(value: SyllabusBlock): Promise<boolean> {
		if (blockDialog === 'create') return syllabusState.addBlock(value);
		const nextBlocks = blocks.map((block) => (block.id === value.id ? value : toSaveBlock(block)));
		return syllabusState.saveBlocks(nextBlocks, value.id);
	}
</script>

<section
	class="flex h-full min-w-0 flex-col"
	aria-label="Folder syllabus"
	data-testid="syllabus-page"
>
	{#if syllabusState.failure}
		<div
			role="alert"
			class="m-6 flex items-center gap-3 rounded-lg border border-destructive/30 bg-destructive/10 p-4 text-sm"
		>
			<p class="min-w-0 flex-1 text-destructive">{syllabusState.failure}</p>
			<Button size="sm" variant="outline" onclick={() => syllabusState.retry()}>Retry</Button>
		</div>
	{:else if syllabusState.missingFolder}
		<div class="m-6 space-y-2 text-sm text-muted-foreground">
			<p>This folder no longer exists.</p>
		</div>
	{:else if syllabus === undefined}
		<div class="flex flex-1 items-center justify-center p-6 text-sm text-muted-foreground">
			<LoaderCircle class="mr-2 size-4 animate-spin" aria-hidden="true" /> Loading syllabus…
		</div>
	{:else if syllabus === null}
		<div
			class="mx-auto flex max-w-md flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
			data-testid="syllabus-empty"
		>
			<h1 class="text-lg font-semibold tracking-tight">{syllabusState.folderName}</h1>
			<p class="text-sm text-muted-foreground">
				No syllabus for this folder yet. Create one to track blocks, linked sessions, concepts, and
				coverage — or ask Chat to draft a syllabus for this folder.
			</p>
			<Button data-testid="syllabus-create-button" onclick={() => (metaDialog = 'create')}>
				<Plus class="size-4" aria-hidden="true" /> Create syllabus
			</Button>
		</div>
	{:else}
		<header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
			<div class="min-w-0 space-y-0.5">
				<div class="flex flex-wrap items-center gap-2">
					<h1 class="truncate text-base font-semibold tracking-tight" data-testid="syllabus-title">
						{syllabus.title}
					</h1>
					{#if countdown}
						<span
							data-testid="syllabus-exam-badge"
							class="inline-flex items-center gap-1 rounded-md border bg-muted/40 px-2 py-0.5 text-xs text-muted-foreground tabular-nums"
						>
							<CalendarDays class="size-3" aria-hidden="true" />
							{countdown.label}
						</span>
					{/if}
					{#if syllabus.coverage && syllabus.coverage_stale}
						<span
							data-testid="syllabus-coverage-stale"
							class="rounded-md border border-warning/35 bg-warning/10 px-1.5 py-0.5 text-xs font-medium text-warning"
						>
							Outdated
						</span>
					{/if}
				</div>
				<div class="flex flex-wrap items-center gap-2 text-xs text-muted-foreground tabular-nums">
					<span data-testid="syllabus-progress">
						{progress.done} of {progress.total} core blocks done
					</span>
					{#if syllabus.description || syllabusState.folderInstructions}
						<button
							type="button"
							data-testid="syllabus-description-toggle"
							aria-expanded={descriptionOpen}
							onclick={() => (descriptionOpen = !descriptionOpen)}
							class="inline-flex items-center gap-0.5 text-muted-foreground transition-colors hover:text-foreground"
						>
							Details
							<ChevronDown
								aria-hidden="true"
								class={cn('size-3 transition-transform', descriptionOpen && 'rotate-180')}
							/>
						</button>
					{/if}
				</div>
				{#if descriptionOpen && (syllabus.description || syllabusState.folderInstructions)}
					<div class="max-w-3xl space-y-2 pt-1.5 text-xs leading-relaxed text-muted-foreground">
						{#if syllabus.description}
							<p data-testid="syllabus-description">{syllabus.description}</p>
						{/if}
						{#if syllabusState.folderInstructions}
							<div
								class="border-l-2 border-border pl-2.5"
								data-testid="syllabus-folder-instructions"
							>
								<div class="flex items-center gap-2">
									<span class="text-xs font-medium tracking-wide uppercase">
										Folder instructions
									</span>
									<button
										type="button"
										class="min-h-7 text-xs underline-offset-2 hover:text-foreground hover:underline"
										onclick={() => (instructionsDialogOpen = true)}
									>
										Edit
									</button>
								</div>
								<p class="mt-0.5 whitespace-pre-wrap text-foreground/85">
									{syllabusState.folderInstructions}
								</p>
							</div>
						{/if}
					</div>
				{/if}
			</div>
			<div class="flex flex-wrap items-center gap-1.5">
				<button
					type="button"
					data-testid="syllabus-teaching-style-toggle"
					data-style={teachingStyle}
					aria-pressed={teachingStyle === 'problem_first'}
					disabled={togglingStyle}
					title={TEACHING_STYLE_META[teachingStyle].description}
					onclick={() => void toggleTeachingStyle()}
					class={cn(
						'inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium transition-colors',
						teachingStyle === 'problem_first'
							? 'border-primary/40 bg-primary/10 text-primary hover:bg-primary/15'
							: 'bg-background text-muted-foreground hover:text-foreground'
					)}
				>
					{#if teachingStyle === 'problem_first'}
						<Target class="size-3.5" aria-hidden="true" />
					{:else}
						<Layers class="size-3.5" aria-hidden="true" />
					{/if}
					{TEACHING_STYLE_META[teachingStyle].label}
				</button>
				<div
					role="group"
					aria-label="View mode"
					class="inline-flex rounded-md border bg-background p-0.5"
				>
					<button
						type="button"
						data-testid="syllabus-view-graph"
						aria-pressed={viewMode === 'graph'}
						onclick={() => (viewMode = 'graph')}
						class={cn(
							'inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium transition-colors',
							viewMode === 'graph'
								? 'bg-accent text-foreground'
								: 'text-muted-foreground hover:text-foreground'
						)}
					>
						<Network class="size-3.5" aria-hidden="true" /> Graph
					</button>
					<button
						type="button"
						data-testid="syllabus-view-list"
						aria-pressed={viewMode === 'list'}
						onclick={() => (viewMode = 'list')}
						class={cn(
							'inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium transition-colors',
							viewMode === 'list'
								? 'bg-accent text-foreground'
								: 'text-muted-foreground hover:text-foreground'
						)}
					>
						<List class="size-3.5" aria-hidden="true" /> List
					</button>
				</div>
				<Button
					variant="outline"
					size="sm"
					disabled={syllabusState.checkingCoverage || blocks.length === 0}
					data-testid="syllabus-check-coverage"
					onclick={() => void syllabusState.checkCoverage()}
				>
					{#if syllabusState.checkingCoverage}
						<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Checking…
					{:else}
						<Sparkles class="size-3.5" aria-hidden="true" /> Check coverage
					{/if}
				</Button>
				<Button
					variant="outline"
					size="sm"
					data-testid="syllabus-add-block"
					onclick={() => (blockDialog = 'create')}
				>
					<Plus class="size-3.5" aria-hidden="true" /> Add block
				</Button>
				<Button
					variant="ghost"
					size="sm"
					data-testid="syllabus-instructions-button"
					title="Folder instructions"
					onclick={() => (instructionsDialogOpen = true)}
				>
					<FileText class="size-3.5" aria-hidden="true" />
					Instructions
					{#if syllabusState.folderInstructions}
						<span class="size-1.5 rounded-full bg-primary" aria-hidden="true"></span>
					{/if}
				</Button>
				<Button
					variant="ghost"
					size="icon-sm"
					aria-label="Edit syllabus"
					data-testid="syllabus-edit-button"
					onclick={() => (metaDialog = 'edit')}
				>
					<Pencil class="size-3.5" />
				</Button>
			</div>
		</header>

		{#if syllabusState.actionError}
			<div
				role="alert"
				data-testid="syllabus-action-error"
				class="flex shrink-0 items-center justify-between gap-2 border-b bg-destructive/10 px-4 py-2 text-xs text-destructive"
			>
				<span class="min-w-0 flex-1">{syllabusState.actionError}</span>
				<Button variant="ghost" size="xs" onclick={() => syllabusState.clearActionError()}>
					Dismiss
				</Button>
			</div>
		{/if}

		{#if blocks.length === 0}
			<div class="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
				<p class="text-sm text-muted-foreground">
					No blocks yet. Add your first topic block or ask Chat to propose a syllabus.
				</p>
				<Button size="sm" onclick={() => (blockDialog = 'create')}>
					<Plus class="size-3.5" aria-hidden="true" /> Add block
				</Button>
			</div>
		{:else}
			<div class="flex min-h-0 flex-1 flex-col overflow-y-auto md:flex-row md:overflow-hidden">
				<div
					class={cn(
						'min-w-0 md:min-h-0 md:flex-1 md:overflow-y-auto',
						viewMode === 'graph' ? 'min-h-64 shrink-0' : 'shrink-0'
					)}
				>
					{#if viewMode === 'graph'}
						<SyllabusDag
							{blocks}
							selectedId={selectedBlock?.id}
							onselect={(id) => syllabusState.selectBlock(id)}
						/>
					{:else}
						<SyllabusList
							{blocks}
							selectedId={selectedBlock?.id}
							{coverageByBlock}
							onselect={(id) => syllabusState.selectBlock(id)}
						/>
					{/if}
				</div>
				{#if selectedBlock}
					<aside
						class="w-full shrink-0 border-t bg-sidebar/20 md:w-96 md:overflow-y-auto md:border-t-0 md:border-l xl:w-[26rem]"
						aria-label="Block details"
					>
						<BlockDetail
							block={selectedBlock}
							blockCoverage={selectedCoverage}
							launching={syllabusState.launching}
							busy={Boolean(syllabusState.launching)}
							onstatus={(status) => syllabusState.updateBlock(selectedBlock.id, { status })}
							onedit={() => (blockDialog = 'edit')}
							ondelete={() => void syllabusState.deleteBlock(selectedBlock.id)}
							onlaunch={launchBlock}
							onunlinksession={(sessionId) =>
								syllabusState.updateBlock(selectedBlock.id, { unlink_session_id: sessionId })}
							onunlinkconcept={(conceptId) =>
								syllabusState.updateBlock(selectedBlock.id, { unlink_concept_id: conceptId })}
							onopenconceptpicker={() => void openConceptPicker()}
							onopensessionpicker={() => void openSessionPicker()}
						/>
					</aside>
				{/if}
			</div>
		{/if}
	{/if}
</section>

{#if metaDialog}
	<SyllabusMetaDialog
		mode={metaDialog}
		initialTitle={metaDialog === 'edit' && syllabus ? syllabus.title : syllabusState.folderName}
		initialDescription={metaDialog === 'edit' ? syllabus?.description : ''}
		initialExamDate={metaDialog === 'edit' ? syllabus?.exam_date : ''}
		initialTeachingStyle={metaDialog === 'edit' ? syllabus?.teaching_style : 'first_principles'}
		onsave={saveMeta}
		ondelete={metaDialog === 'edit' ? () => syllabusState.deleteSyllabus() : undefined}
		onclose={() => (metaDialog = null)}
	/>
{/if}

{#if blockDialog}
	<BlockEditorDialog
		mode={blockDialog}
		block={blockDialog === 'edit' ? selectedBlock : undefined}
		allBlocks={blocks}
		onsave={saveBlock}
		onclose={() => (blockDialog = null)}
	/>
{/if}

{#if conceptPickerOpen && selectedBlock}
	<ConceptPickerDialog
		nodes={syllabusState.graph?.nodes ?? []}
		folderSessionIds={syllabusState.folderSessionIds}
		manualIds={new Set(selectedBlock.concept_ids ?? [])}
		derivedIds={new Set(selectedBlock.derived_concept_ids ?? [])}
		onlink={async (conceptId) => {
			await syllabusState.updateBlock(selectedBlock.id, { link_concept_id: conceptId });
		}}
		onclose={() => (conceptPickerOpen = false)}
	/>
{/if}

{#if sessionPickerOpen && selectedBlock}
	<SessionPickerDialog
		sessions={syllabusState.sessions ?? []}
		folderSessionIds={syllabusState.folderSessionIds}
		linkedIds={new Set(selectedBlock.session_ids ?? [])}
		onlink={async (sessionId) => {
			await syllabusState.updateBlock(selectedBlock.id, { link_session_id: sessionId });
		}}
		onclose={() => (sessionPickerOpen = false)}
	/>
{/if}

{#if instructionsDialogOpen}
	<FolderInstructionsDialog
		folder={{
			name: syllabusState.folderName,
			instructions: syllabusState.folderInstructions
		}}
		onsave={(instructions) => syllabusState.saveFolderInstructions(instructions)}
		onclose={() => (instructionsDialogOpen = false)}
	/>
{/if}

{#if syllabusState.setup}
	<SetupDialog
		onclose={() => (syllabusState.setup = false)}
		ondone={() => (syllabusState.setup = false)}
	/>
{/if}
