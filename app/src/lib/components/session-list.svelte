<script lang="ts">
	import { onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { Ellipsis, FolderPlus, ListFilter, LoaderCircle, Search, X } from '@lucide/svelte';
	import { listSyllabi, type SessionItem, type SourceFolder } from '#lib/api/client.js';
	import { forgetCodeSession } from '#lib/code/live-terminals.svelte.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import CoverageMenuBlock from '#lib/graph/coverage-menu-block.svelte';
	import { extractsToGraph } from '#lib/graph/session-kinds.js';
	import FolderFilesDialog from '#lib/files/folder-files-dialog.svelte';
	import DeleteSessionDialog from '#lib/graph/delete-session-dialog.svelte';
	import { SourceDirectoryReader } from '#lib/graph/source-directory.svelte.js';
	import SourceDragRow from '#lib/graph/source-drag-row.svelte';
	import { SourceDrop } from '#lib/graph/source-drop.svelte.js';
	import {
		buildSessionTree,
		flattenSessionTree,
		folderChoices,
		folderHoldsNoSources
	} from '#lib/graph/source-organization.js';
	import {
		creatableKinds,
		kindChoice,
		newSessionQuery,
		type NewSessionMode
	} from './new-session-query.js';
	import FolderInstructionsDialog from './folder-instructions-dialog.svelte';
	import NewFolderRow from './new-folder-row.svelte';
	import RenameSession from './rename-session.svelte';
	import SidebarFolderRow from './sidebar-folder-row.svelte';
	import SidebarGuides from './sidebar-guides.svelte';
	import { sessionIndent } from './sidebar-indent.js';
	import { sidebarSearch } from '#lib/session/sidebar-search.svelte.js';
	import { SessionRows } from '#lib/session/session-rows.svelte.js';
	import {
		isSearchFolded,
		kindIncludes,
		noSearchFolds,
		readOpenFolders,
		saveOpenFolders,
		sessionMeta,
		shortTime,
		toggleSearchFold,
		unfoldSearchFold,
		walkIndex
	} from '#lib/session/session-list-model.js';
	import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
	import { markLeaving, unmarkLeaving } from '#lib/session/leaving-sessions.js';
	import { cn } from '#lib/utils.js';
	const rows = new SessionRows();
	const folders = new SourceDirectoryReader();
	const openFolders = new SvelteSet<string>(readOpenFolders());
	let syllabusFolderIds = $state<ReadonlySet<string>>(new Set());
	let syllabusAbort: AbortController | undefined;
	const filterKinds = creatableKinds();
	const organization = $derived(folders.directory?.organization);
	const drop = new SourceDrop(
		() => organization,
		(action) => folders.change(action)
	);
	const draggable = $derived(organization !== undefined && !layout.coarse);
	let query = $state('');
	let searchFolds = $state(noSearchFolds);
	let walked = $state<number | null>(null);
	let search = $state<HTMLInputElement | null>(null);
	let list = $state<HTMLDivElement>();
	const searching = $derived(query.trim() !== '');
	const isOpen = (id: string) =>
		searching ? !isSearchFolded(searchFolds, query, id) : openFolders.has(id);
	const treeRows = $derived(
		flattenSessionTree(
			buildSessionTree(rows.rows, organization, {
				query,
				include: kindIncludes(sessionKindFilter.kinds)
			}),
			isOpen
		)
	);
	const shown = $derived(treeRows.flatMap((row) => (row.type === 'session' ? [row.session] : [])));
	const walkedId = $derived(walked === null ? null : (shown[walked]?.id ?? null));
	let deleting = $state<SessionItem | null>(null);
	let filesFolder = $state<{ id: string; name: string } | null>(null);
	let instructionsFolder = $state<SourceFolder | null>(null);
	let renaming = $state<string | null>(null);
	let renamingFolder = $state<string | null>(null);
	let creatingIn = $state<{ parentId: string | null } | null>(null);
	let now = $state(new Date());
	async function loadSyllabi() {
		syllabusAbort?.abort();
		const abort = (syllabusAbort = new AbortController());
		try {
			const ids = await listSyllabi(abort.signal);
			if (!abort.signal.aborted) syllabusFolderIds = new Set(ids);
		} catch {
			// Keep the previous indicator state if a background refresh fails or aborts.
		}
	}
	onMount(() => {
		rows.reload();
		void loadSyllabi();
		const refreshList = (event: Event) => rows.changed((event as CustomEvent<string>).detail ?? '');
		const refreshSyllabi = () => void loadSyllabi();
		window.addEventListener('verstehen:session-list-changed', refreshList);
		window.addEventListener('verstehen:syllabus-changed', refreshSyllabi);
		const timer = setInterval(() => {
			now = new Date();
		}, 30_000);
		return () => {
			rows.dispose();
			folders.dispose();
			syllabusAbort?.abort();
			window.removeEventListener('verstehen:session-list-changed', refreshList);
			window.removeEventListener('verstehen:syllabus-changed', refreshSyllabi);
			clearInterval(timer);
		};
	});
	async function removed(id: string) {
		forgetCodeSession(id);
		markLeaving(id);
		rows.removed(id);
		deleting = null;
		if (page.params.id === id) await goto(resolve('/(lesson)/session/new'));
	}
	function setFolderOpen(id: string, open: boolean) {
		if (open) openFolders.add(id);
		else openFolders.delete(id);
		saveOpenFolders(openFolders);
	}
	function toggleFolder(id: string) {
		if (searching) searchFolds = toggleSearchFold(searchFolds, query, id);
		else setFolderOpen(id, !openFolders.has(id));
	}
	function startSubfolder(parentId: string) {
		if (searching) searchFolds = unfoldSearchFold(searchFolds, query, parentId);
		else setFolderOpen(parentId, true);
		creatingIn = { parentId };
	}
	function setQuery(value: string) {
		query = value;
		walked = null;
	}
	function searchKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape') {
			event.preventDefault();
			event.stopPropagation();
			search?.blur();
			return;
		}
		if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey || event.isComposing)
			return;
		if (shown.length === 0) return;
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			walked = walkIndex(walked, event.key === 'ArrowDown' ? 1 : -1, shown.length);
		} else if (event.key === 'Enter') {
			event.preventDefault();
			const target = shown[walked !== null && walked < shown.length ? walked : 0];
			walked = null;
			search?.blur();
			void goto(resolve('/(lesson)/session/[id]', { id: target.id }));
		}
	}
	$effect(() => {
		if (!sidebarSearch.wanted || !search) return;
		const field = search;
		sidebarSearch.wanted = false;
		requestAnimationFrame(() => field.focus());
	});
	$effect(() => {
		if (walkedId === null) return;
		list
			?.querySelector(`[data-source-drag-row="${CSS.escape(walkedId)}"]`)
			?.scrollIntoView({ block: 'nearest' });
	});
	function createFolder(parentId: string | null, name: string) {
		return folders.change({ action: 'create-folder', name, parent_id: parentId });
	}
	function moveSession(id: string, parentId: string | null) {
		folders.change({ action: 'move', kind: 'source', id, parent_id: parentId }).catch(() => {});
	}
	function startSessionIn(folderId: string, mode: NewSessionMode) {
		// eslint-disable-next-line svelte/no-navigation-without-resolve
		void goto(resolve('/(lesson)/session/new') + newSessionQuery(mode, folderId));
	}
	/** Opens the row's context menu under its menu button, for mouse and keyboard alike. */
	function openRowMenu(event: MouseEvent & { currentTarget: HTMLButtonElement }) {
		event.preventDefault();
		const box = event.currentTarget.getBoundingClientRect();
		event.currentTarget.dispatchEvent(
			new MouseEvent('contextmenu', { bubbles: true, clientX: box.left, clientY: box.bottom })
		);
	}
	function deleteFolder(id: string) {
		const directory = folders.directory;
		if (!directory || !folderHoldsNoSources(directory, id)) return;
		folders.removeFolderTree(id).catch(() => {});
	}
</script>

{#snippet sessionRow(session: SessionItem, depth: number, parentId: string | null)}
	<SourceDragRow
		kind="source"
		id={session.id}
		name={session.title}
		enabled={draggable && renaming !== session.id}
		ondragitem={(item) => drop.drag(item)}
		{...drop.props(parentId)}
	>
		<ContextMenu.Root>
			<ContextMenu.Trigger
				class={cn(
					'group/row relative block rounded-md hover:bg-sidebar-accent',
					walkedId === session.id && 'bg-sidebar-accent',
					page.params.id === session.id && 'bg-sidebar-accent font-medium'
				)}
				data-walked={walkedId === session.id}
			>
				<SidebarGuides {depth} />
				{#if renaming === session.id}
					<div class="py-1.5 pr-2" style:padding-left={sessionIndent(depth)}>
						<RenameSession
							id={session.id}
							title={session.title}
							onrenamed={() => {
								renaming = null;
								rows.changed(session.id);
							}}
							initiallyEditing
							oncancel={() => (renaming = null)}
						/>
					</div>
				{:else}
					{@const choice = kindChoice(session.kind)}
					{@const meta = sessionMeta(session, now)}
					<a
						href={resolve('/(lesson)/session/[id]', { id: session.id })}
						class="flex min-w-0 items-center gap-2 rounded-md py-1.5 pr-1.5 text-sm coarse:min-h-11"
						style:padding-left={sessionIndent(depth)}
						title={`${session.title} · ${meta}`}
						aria-current={page.params.id === session.id ? 'page' : undefined}
						onclick={() => (walked = null)}
					>
						<span data-source-icon class="flex shrink-0 text-muted-foreground/80">
							<choice.icon aria-label={`${choice.label} session`} class="size-3.5" />
						</span>
						<span class="min-w-0 flex-1 truncate">{session.title}</span>
						<span class="sr-only">{meta}</span>
						<span
							aria-hidden="true"
							class="flex min-w-6 shrink-0 items-center justify-end gap-1.5 text-xs text-muted-foreground tabular-nums transition-opacity group-focus-within/row:opacity-0 group-hover/row:opacity-0"
						>
							{#if session.busy || session.compacting}<LoaderCircle
									class="size-3 animate-spin"
								/>{:else}
								{#if session.pending_question || (session.kind === 'practice' && session.pending_problem)}<span
										data-testid="session-waiting"
										class="size-1.5 rounded-full bg-primary"
									></span>{/if}
								{shortTime(session.updated_at, now)}
							{/if}
						</span>
					</a>
					<button
						type="button"
						aria-label={`More actions for ${session.title}`}
						data-testid="session-row-menu"
						class="absolute top-1/2 right-1 flex size-6 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground opacity-0 transition-opacity group-focus-within/row:opacity-100 group-hover/row:opacity-100 hover:bg-background/60 hover:text-foreground focus-visible:opacity-100 coarse:hidden"
						onclick={openRowMenu}
					>
						<Ellipsis class="size-3.5" />
					</button>
				{/if}
			</ContextMenu.Trigger>
			<ContextMenu.Content>
				<ContextMenu.Item
					onclick={() => {
						renaming = session.id;
					}}
				>
					Rename
				</ContextMenu.Item><ContextMenu.Item
					variant="destructive"
					onclick={() => {
						deleting = session;
						markLeaving(session.id);
					}}
				>
					Delete
				</ContextMenu.Item>
				{#if organization}
					<ContextMenu.Sub>
						<ContextMenu.SubTrigger data-testid="move-to-folder">
							Move to folder
						</ContextMenu.SubTrigger>
						<ContextMenu.SubContent data-testid="move-to-folder-menu">
							<ContextMenu.Item
								disabled={parentId === null}
								onclick={() => moveSession(session.id, null)}
							>
								No folder
							</ContextMenu.Item>
							{#each folderChoices(organization) as choice (choice.id)}
								<ContextMenu.Item
									disabled={parentId === choice.id}
									style="padding-left: {0.5 + choice.depth * 0.75}rem"
									onclick={() => moveSession(session.id, choice.id)}
								>
									{choice.name}
								</ContextMenu.Item>
							{/each}
						</ContextMenu.SubContent>
					</ContextMenu.Sub>
				{/if}
				{#if extractsToGraph(session.kind)}
					<ContextMenu.Separator />
					<CoverageMenuBlock sessionId={session.id} />
				{/if}
			</ContextMenu.Content>
		</ContextMenu.Root>
	</SourceDragRow>
{/snippet}

<div bind:this={list} data-testid="session-list" class="flex flex-1 flex-col gap-px">
	{#if rows.error}<p role="alert" class="px-3 text-xs text-destructive">{rows.error}</p>{/if}
	{#if folders.failure}
		<p
			role="alert"
			data-testid="sidebar-folder-error"
			class="flex items-start gap-2 px-3 text-xs text-destructive"
		>
			<span class="min-w-0 flex-1">{folders.failure}</span>
			<button
				type="button"
				class="shrink-0 text-muted-foreground hover:text-foreground"
				onclick={() => folders.clearFailure()}
			>
				Dismiss
			</button>
		</p>
	{/if}
	<div class="mb-1 flex items-center gap-1">
		<div class="relative min-w-0 flex-1">
			<Search
				aria-hidden="true"
				class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground/70"
			/>
			<Input
				bind:ref={search}
				value={query}
				data-testid="session-search"
				placeholder="Search…"
				aria-label="Search sessions"
				spellcheck={false}
				autocomplete="off"
				class="h-8 pr-9 pl-8 text-xs coarse:h-11 coarse:pr-12 coarse:text-base"
				oninput={(event) => setQuery(event.currentTarget.value)}
				onkeydown={searchKeydown}
			/>
			<DropdownMenu.Root>
				<DropdownMenu.Trigger
					aria-label="Filter by session type"
					data-testid="session-kind-filter"
					class={cn(
						'absolute top-1/2 right-1 flex size-6 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground aria-expanded:bg-sidebar-accent coarse:size-9',
						sessionKindFilter.kinds.length > 0 && 'text-foreground'
					)}
				>
					<ListFilter class="size-3.5" />
				</DropdownMenu.Trigger>
				<DropdownMenu.Content align="end" class="min-w-40">
					<DropdownMenu.Label>Show types</DropdownMenu.Label>
					{#each filterKinds as choice (choice.mode)}
						<DropdownMenu.CheckboxItem
							checked={sessionKindFilter.kinds.includes(choice.mode)}
							onCheckedChange={() => sessionKindFilter.toggle(choice.mode)}
							data-testid={`kind-filter-${choice.mode}`}
						>
							<choice.icon aria-hidden="true" class="size-3.5 text-muted-foreground" />
							{choice.label}
						</DropdownMenu.CheckboxItem>
					{/each}
				</DropdownMenu.Content>
			</DropdownMenu.Root>
		</div>
		{#if organization}
			<button
				type="button"
				aria-label="Add folder"
				data-testid="sidebar-add-folder"
				class="flex shrink-0 items-center justify-center rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground coarse:size-11"
				onclick={() => (creatingIn = { parentId: null })}
			>
				<FolderPlus class="size-4" />
			</button>
		{/if}
	</div>
	{#if sessionKindFilter.kinds.length}
		<div
			role="group"
			aria-label="Session type filter"
			data-testid="session-kind-chips"
			class="mb-1 flex flex-wrap gap-1"
		>
			{#each sessionKindFilter.kinds as kind (kind)}
				{@const choice = kindChoice(kind)}
				<button
					type="button"
					aria-label={`Remove ${choice.label} filter`}
					data-testid={`kind-chip-${kind}`}
					class="flex items-center gap-1 rounded-md border bg-background py-0.5 pr-1 pl-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground coarse:min-h-9"
					onclick={() => sessionKindFilter.toggle(kind)}
				>
					<choice.icon aria-hidden="true" class="size-3" />
					{choice.label}
					<X aria-hidden="true" class="size-3" />
				</button>
			{/each}
		</div>
	{/if}
	{#if creatingIn?.parentId === null}
		<NewFolderRow
			depth={0}
			oncreate={(name) => createFolder(null, name)}
			ondone={() => (creatingIn = null)}
		/>
	{/if}
	{#if !treeRows.length && !rows.error}<p class="px-3 text-xs text-muted-foreground">
			{searching
				? 'No sessions match'
				: rows.rows.length
					? 'No sessions of these types'
					: 'No sessions yet'}
		</p>{/if}
	{#each treeRows as row (row.type === 'folder' ? `folder:${row.folder.id}` : row.session.id)}
		{#if row.type === 'folder'}
			<SidebarFolderRow
				{...drop.props(row.folder.id)}
				folder={row.folder}
				depth={row.depth}
				open={row.open}
				dropActive={drop.target === row.folder.id}
				renaming={renamingFolder === row.folder.id}
				{draggable}
				canDelete={folders.directory !== undefined &&
					folderHoldsNoSources(folders.directory, row.folder.id)}
				hasSyllabus={syllabusFolderIds.has(row.folder.id)}
				ontoggle={() => toggleFolder(row.folder.id)}
				onrename={(name) => folders.change({ action: 'rename-folder', id: row.folder.id, name })}
				onrenamed={() => (renamingFolder = null)}
				onstartrename={() => (renamingFolder = row.folder.id)}
				onnewsubfolder={() => startSubfolder(row.folder.id)}
				onnewsession={(mode) => startSessionIn(row.folder.id, mode)}
				onfiles={() => (filesFolder = { id: row.folder.id, name: row.folder.name })}
				oninstructions={() => (instructionsFolder = row.folder)}
				onsyllabus={() =>
					void goto(resolve('/(lesson)/folder/[id]/syllabus', { id: row.folder.id }))}
				ondelete={() => deleteFolder(row.folder.id)}
				ondragitem={(item) => drop.drag(item)}
			/>
			{#if row.open && creatingIn?.parentId === row.folder.id}
				<NewFolderRow
					depth={row.depth + 1}
					oncreate={(name) => createFolder(row.folder.id, name)}
					ondone={() => (creatingIn = null)}
				/>
			{/if}
		{:else}
			{@render sessionRow(row.session, row.depth, row.parentId)}
		{/if}
	{/each}
	{#if organization}
		<div
			data-testid="sidebar-root-drop"
			aria-label="Move outside folders"
			data-drop-active={drop.target === null}
			class={cn(
				'min-h-16 flex-1 rounded-lg transition-colors',
				drop.target === null && 'bg-accent/30'
			)}
			{...drop.props(null)}
		></div>
	{/if}
</div>
{#if deleting}
	<DeleteSessionDialog
		session={deleting}
		onclose={() => {
			if (deleting) unmarkLeaving(deleting.id);
			deleting = null;
		}}
		ondeleted={(id) => void removed(id)}
	/>
{/if}
{#if filesFolder}
	<FolderFilesDialog folder={filesFolder} onclose={() => (filesFolder = null)} />
{/if}
{#if instructionsFolder}
	{@const folder = instructionsFolder}
	<FolderInstructionsDialog
		{folder}
		onsave={(instructions) =>
			folders.change({ action: 'set-folder-instructions', id: folder.id, instructions })}
		onclose={() => (instructionsFolder = null)}
	/>
{/if}
