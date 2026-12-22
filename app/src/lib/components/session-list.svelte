<script lang="ts">
	import { onMount, tick } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import {
		Archive,
		ChevronRight,
		Ellipsis,
		FolderPlus,
		ListFilter,
		LoaderCircle,
		Pin,
		Search,
		X
	} from '@lucide/svelte';
	import {
		getFolderFiles,
		listSyllabi,
		type DeleteMode,
		type FolderDeletionScope,
		type SessionItem,
		type SourceFolder
	} from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import { forgetCodeSession } from '#lib/code/live-terminals.svelte.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import CoverageMenuBlock from '#lib/graph/coverage-menu-block.svelte';
	import { extractsToGraph } from '#lib/graph/session-kinds.js';
	import FolderFilesDialog from '#lib/files/folder-files-dialog.svelte';
	import DeleteFolderDialog from '#lib/graph/delete-folder-dialog.svelte';
	import DeleteSessionDialog from '#lib/graph/delete-session-dialog.svelte';
	import { SourceDirectoryReader } from '#lib/graph/source-directory.svelte.js';
	import SourceDragRow from '#lib/graph/source-drag-row.svelte';
	import { SourceDrop } from '#lib/graph/source-drop.svelte.js';
	import {
		buildSessionTree,
		flattenSessionTree,
		folderChoices,
		folderDeletionScope,
		placedFolderId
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
		pinnedSessions,
		readOpenFolders,
		readSidebarIds,
		saveOpenFolders,
		saveSidebarIds,
		sidebarStorageKey,
		sessionMeta,
		shortTime,
		toggleSidebarId,
		toggleSearchFold,
		unfoldSearchFold,
		walkIndex
	} from '#lib/session/session-list-model.js';
	import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
	import { markLeaving, unmarkLeaving } from '#lib/session/leaving-sessions.js';
	import { cn } from '#lib/utils.js';
	import { openRowMenu } from '#lib/components/row-menu.js';
	const rows = new SessionRows();
	const folders = new SourceDirectoryReader();
	const openFolders = new SvelteSet<string>(readOpenFolders());
	let pinnedIds = $state<string[]>(readSidebarIds('pinned'));
	let archivedIds = $state(readSidebarIds('archived'));
	const archivedSet = $derived(new Set(archivedIds));
	const activeRows = $derived(rows.rows.filter((session) => !archivedSet.has(session.id)));
	const pinnedSet = $derived(new Set(pinnedIds));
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
	const hasKindFilter = $derived(sessionKindFilter.kinds.length > 0);
	const kindMatches = $derived(kindIncludes(sessionKindFilter.kinds));
	const isOpen = (id: string) =>
		searching ? !isSearchFolded(searchFolds, query, id) : openFolders.has(id);
	const pinnedRows = $derived(searching ? [] : pinnedSessions(activeRows, pinnedIds, kindMatches));
	const archiveRows = $derived(
		buildSessionTree(rows.rows, undefined, {
			query,
			include: (session) => archivedSet.has(session.id) && kindMatches(session)
		}).flatMap((row) => (row.type === 'session' ? [row.session] : []))
	);
	let archiveOpen = $state(false);
	let archiveButton = $state<HTMLButtonElement>();
	const treeRows = $derived(
		flattenSessionTree(
			buildSessionTree(activeRows, organization, {
				query,
				include: kindMatches
			}),
			isOpen
		)
	);
	const walkRows = $derived([
		...pinnedRows.map((session) => ({ key: `pinned:${session.id}`, session })),
		...treeRows.flatMap((row) =>
			row.type === 'session' ? [{ key: `tree:${row.session.id}`, session: row.session }] : []
		),
		...(archiveOpen
			? archiveRows.map((session) => ({ key: `archive:${session.id}`, session }))
			: [])
	]);
	const walkedKey = $derived(walked === null ? null : (walkRows[walked]?.key ?? null));
	let deleting = $state<SessionItem | null>(null);
	let deletingFolder = $state<{
		folder: SourceFolder;
		scope: FolderDeletionScope;
		parentName: string | null;
		hasSyllabus: boolean;
		hasInstructions: boolean;
		hasAttachedFiles: boolean;
	} | null>(null);
	let filesFolder = $state<{ id: string; name: string } | null>(null);
	let instructionsFolder = $state<SourceFolder | null>(null);
	let menuRow = $state<string>();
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
		const refreshSidebar = ({ key }: StorageEvent) => {
			if (!key || key === sidebarStorageKey('archived')) archivedIds = readSidebarIds('archived');
			if (!key || key === sidebarStorageKey('pinned')) pinnedIds = readSidebarIds('pinned');
		};
		window.addEventListener('storage', refreshSidebar);
		window.addEventListener('verstehen:session-list-changed', refreshList);
		window.addEventListener('verstehen:syllabus-changed', refreshSyllabi);
		const timer = setInterval(() => {
			now = new Date();
		}, 30_000);
		return () => {
			window.removeEventListener('storage', refreshSidebar);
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
		if (pinnedSet.has(id)) {
			pinnedIds = pinnedIds.filter((item) => item !== id);
			saveSidebarIds('pinned', pinnedIds);
		}
		if (archivedSet.has(id)) {
			archivedIds = archivedIds.filter((item) => item !== id);
			saveSidebarIds('archived', archivedIds);
		}
		deleting = null;
		if (page.params.id === id) await goto(resolve('/(lesson)/session/new'));
	}
	function togglePin(id: string) {
		pinnedIds = toggleSidebarId(pinnedIds, id);
		saveSidebarIds('pinned', pinnedIds);
		walked = null;
	}
	async function toggleArchive(id: string, key: string) {
		const index = walkRows.findIndex((row) => row.key === key);
		const remaining = walkRows.filter((row) => row.session.id !== id);
		const nearby = remaining[index] ?? remaining.at(-1);
		const restoring = archivedSet.has(id);
		archivedIds = toggleSidebarId(archivedIds, id);
		saveSidebarIds('archived', archivedIds);
		walked = null;
		await tick();
		const target = restoring ? `tree:${id}` : nearby?.key;
		const link =
			target &&
			list?.querySelector<HTMLElement>(`[data-sidebar-row-key="${CSS.escape(target)}"] a`);
		(link || archiveButton || search)?.focus();
	}
	function clearFilters() {
		sessionKindFilter.set([]);
		walked = null;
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
		archiveOpen = value.trim() !== '';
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
		if (walkRows.length === 0) return;
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			walked = walkIndex(walked, event.key === 'ArrowDown' ? 1 : -1, walkRows.length);
		} else if (event.key === 'Enter') {
			event.preventDefault();
			const target = walkRows[walked !== null && walked < walkRows.length ? walked : 0].session;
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
		if (walkedKey === null) return;
		list
			?.querySelector(`[data-sidebar-row-key="${CSS.escape(walkedKey)}"]`)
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
	async function finishFolderDelete(
		id: string,
		mode: DeleteMode,
		scope: FolderDeletionScope,
		hasSyllabus: boolean
	) {
		const result = await folders.removeFolder(id, mode, scope);
		const deletedIds = new Set(result.deleted_chat_ids);
		for (const chatId of deletedIds) {
			forgetCodeSession(chatId);
			markLeaving(chatId);
			rows.removed(chatId);
		}
		if (deletedIds.size > 0) {
			if (pinnedIds.some((item) => deletedIds.has(item))) {
				pinnedIds = pinnedIds.filter((item) => !deletedIds.has(item));
				saveSidebarIds('pinned', pinnedIds);
			}
			if (archivedIds.some((item) => deletedIds.has(item))) {
				archivedIds = archivedIds.filter((item) => !deletedIds.has(item));
				saveSidebarIds('archived', archivedIds);
			}
		}
		if (hasSyllabus) void loadSyllabi();
		deletingFolder = null;
		if (
			page.params.id &&
			(deletedIds.has(page.params.id) || scope.folder_ids.includes(page.params.id))
		) {
			await goto(resolve('/(lesson)/session/new'));
		}
	}
	async function deleteFolder(id: string) {
		const directory = folders.directory;
		if (!directory) return;
		const folder = (directory.organization.folders ?? []).find((f) => f.id === id);
		const scope = folderDeletionScope(directory, id);
		if (!folder || !scope) return;
		folders.clearFailure();
		const byId = new Map((directory.organization.folders ?? []).map((f) => [f.id, f]));
		const hasSubfolders = scope.folder_ids.length > 1;
		const hasSessions = scope.chat_ids.length > 0;
		const hasNotes = scope.note_ids.length > 0;
		const hasSyllabus = scope.folder_ids.some((fid) => syllabusFolderIds.has(fid));
		const hasInstructions = scope.folder_ids.some((fid) =>
			Boolean(byId.get(fid)?.instructions?.trim())
		);
		let hasAttachedFiles = false;
		if (clientMode() !== 'remote') {
			const files = await Promise.all(
				scope.folder_ids.map((fid) =>
					getFolderFiles(fid).catch(() => ({ attachments: [] as unknown[] }))
				)
			);
			hasAttachedFiles = files.some((entry) => entry.attachments.length > 0);
		}
		if (
			!hasSubfolders &&
			!hasSessions &&
			!hasNotes &&
			!hasSyllabus &&
			!hasInstructions &&
			!hasAttachedFiles
		) {
			await finishFolderDelete(id, 'preserve-graph', scope, false).catch(() => {});
			return;
		}
		for (const chatId of scope.chat_ids) markLeaving(chatId);
		deletingFolder = {
			folder,
			scope,
			parentName: scope.parent_id ? (byId.get(scope.parent_id)?.name ?? null) : null,
			hasSyllabus,
			hasInstructions,
			hasAttachedFiles
		};
	}
</script>

{#snippet sessionRowContent(
	session: SessionItem,
	depth: number,
	parentId: string | null,
	rowKey: string
)}
	{@const isActive = page.params.id === session.id}
	<ContextMenu.Root
		onOpenChange={(open) => {
			if (open) menuRow = rowKey;
			else if (menuRow === rowKey) menuRow = undefined;
		}}
	>
		<ContextMenu.Trigger
			class={cn(
				'group/row relative block rounded-md transition-colors hover:bg-sidebar-accent/80',
				walkedKey === rowKey && 'bg-sidebar-accent/70 ring-1 ring-sidebar-ring/50 ring-inset',
				isActive && 'bg-sidebar-accent font-medium text-sidebar-accent-foreground'
			)}
			data-testid={`sidebar-row-${rowKey}`}
			data-sidebar-row-key={rowKey}
			data-walked={walkedKey === rowKey}
			data-active={isActive}
		>
			{#if isActive}
				<span
					aria-hidden="true"
					class="pointer-events-none absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-primary"
				></span>
			{/if}
			<SidebarGuides {depth} />
			{#if renaming === rowKey}
				<div
					class="flex min-h-8 items-center py-1 pr-2 text-[13px] leading-5 coarse:min-h-11"
					style:padding-left={sessionIndent(depth)}
				>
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
				{@const busy = Boolean(session.busy || session.compacting)}
				{@const waiting = Boolean(
					session.pending_question || (session.kind === 'practice' && session.pending_problem)
				)}
				<div class="flex min-h-8 items-center coarse:min-h-11">
					<a
						href={resolve('/(lesson)/session/[id]', { id: session.id })}
						class={cn(
							'flex min-w-0 flex-1 items-center gap-2 rounded-md py-1.5 pr-1 text-[13px] leading-5 coarse:min-h-11',
							isActive
								? 'text-foreground'
								: 'text-sidebar-foreground group-hover/row:text-foreground'
						)}
						style:padding-left={sessionIndent(depth)}
						title={`${session.title} · ${meta}`}
						aria-current={isActive ? 'page' : undefined}
						onclick={() => (walked = null)}
					>
						<span
							data-source-icon
							class={cn(
								'flex shrink-0',
								isActive ? 'text-foreground/80' : 'text-muted-foreground/75'
							)}
						>
							<choice.icon aria-label={`${choice.label} session`} class="size-3.5" />
						</span>
						<span class="min-w-0 flex-1 truncate">{session.title}</span>
						<span class="sr-only">{meta}</span>
						{#if busy}
							<LoaderCircle
								aria-hidden="true"
								data-testid="session-busy"
								class="size-3 shrink-0 animate-spin text-muted-foreground"
							/>
						{:else if waiting}
							<span
								aria-hidden="true"
								data-testid="session-waiting"
								title={meta}
								class="size-2 shrink-0 rounded-full bg-warning ring-2 ring-warning/15"
							></span>
						{/if}
						<span
							aria-hidden="true"
							class="min-w-7 shrink-0 text-right text-xs text-muted-foreground tabular-nums transition-opacity group-focus-within/row:opacity-0 group-hover/row:opacity-0 group-has-aria-expanded/row:opacity-0 coarse:group-focus-within/row:opacity-100 coarse:group-hover/row:opacity-100"
						>
							{busy ? '' : shortTime(session.updated_at, now)}
						</span>
					</a>
					<button
						type="button"
						aria-label={`More actions for ${session.title}`}
						title="More actions"
						aria-haspopup="menu"
						aria-expanded={menuRow === rowKey}
						data-testid="session-row-menu"
						class="absolute top-1/2 right-1 flex size-7 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground opacity-0 transition-opacity group-focus-within/row:opacity-100 group-hover/row:opacity-100 hover:bg-background/60 hover:text-foreground focus-visible:opacity-100 aria-expanded:opacity-100 coarse:static coarse:mr-1 coarse:size-10 coarse:translate-y-0 coarse:opacity-100"
						onclick={openRowMenu}
					>
						<Ellipsis class="size-3.5" />
					</button>
				</div>
			{/if}
		</ContextMenu.Trigger>
		<ContextMenu.Content>
			{#if !archivedSet.has(session.id)}
				<ContextMenu.Item onclick={() => togglePin(session.id)}>
					{pinnedSet.has(session.id) ? 'Unpin' : 'Pin'}
				</ContextMenu.Item>
			{/if}
			<ContextMenu.Item
				onclick={() => {
					renaming = rowKey;
				}}
			>
				Rename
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
			<ContextMenu.Separator />
			<ContextMenu.Item onclick={() => void toggleArchive(session.id, rowKey)}>
				{archivedSet.has(session.id) ? 'Restore to sidebar' : 'Archive on this device'}
			</ContextMenu.Item>
			<ContextMenu.Separator />
			<ContextMenu.Item
				variant="destructive"
				onclick={() => {
					deleting = session;
					markLeaving(session.id);
				}}
			>
				Delete
			</ContextMenu.Item>
		</ContextMenu.Content>
	</ContextMenu.Root>
{/snippet}

{#snippet sessionRow(
	session: SessionItem,
	depth: number,
	parentId: string | null,
	rowKey: string,
	draggableRow: boolean
)}
	{#if draggableRow}
		<SourceDragRow
			kind="source"
			id={session.id}
			name={session.title}
			enabled={draggable && renaming !== rowKey}
			ondragitem={(item) => drop.drag(item)}
			{...drop.props(parentId)}
		>
			{@render sessionRowContent(session, depth, parentId, rowKey)}
		</SourceDragRow>
	{:else}
		<div data-pinned-session-row={session.id}>
			{@render sessionRowContent(session, depth, parentId, rowKey)}
		</div>
	{/if}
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
				class={cn(
					'h-8 pl-8 text-xs coarse:h-11 coarse:text-base',
					query ? 'pr-14 coarse:pr-20' : 'pr-8 coarse:pr-11'
				)}
				oninput={(event) => setQuery(event.currentTarget.value)}
				onkeydown={searchKeydown}
			/>
			<div class="absolute top-1/2 right-1 flex -translate-y-1/2 items-center gap-0.5">
				{#if query}
					<button
						type="button"
						aria-label="Clear search"
						title="Clear search"
						data-testid="session-search-clear"
						class="flex size-6 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground coarse:size-10"
						onclick={() => {
							setQuery('');
							search?.focus();
						}}
					>
						<X class="size-3.5" />
					</button>
				{/if}
				<DropdownMenu.Root>
					<DropdownMenu.Trigger
						aria-label="Filter by session type"
						title={hasKindFilter ? 'Filter by session type (active)' : 'Filter by session type'}
						data-testid="session-kind-filter"
						class={cn(
							'flex size-6 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground aria-expanded:bg-sidebar-accent coarse:size-10',
							hasKindFilter && 'bg-sidebar-accent text-foreground'
						)}
					>
						<ListFilter class="size-3.5" />
					</DropdownMenu.Trigger>
					<DropdownMenu.Content align="end" class="min-w-40">
						<DropdownMenu.Label>Show types</DropdownMenu.Label>
						{#each filterKinds as choice (choice.mode)}
							<DropdownMenu.CheckboxItem
								checked={sessionKindFilter.kinds.includes(choice.mode)}
								onCheckedChange={() => {
									sessionKindFilter.toggle(choice.mode);
									walked = null;
								}}
								data-testid={`kind-filter-${choice.mode}`}
							>
								<choice.icon aria-hidden="true" class="size-3.5 text-muted-foreground" />
								{choice.label}
							</DropdownMenu.CheckboxItem>
						{/each}
						{#if hasKindFilter}
							<DropdownMenu.Separator />
							<DropdownMenu.Item data-testid="session-kind-filter-clear" onclick={clearFilters}>
								Clear filters
							</DropdownMenu.Item>
						{/if}
					</DropdownMenu.Content>
				</DropdownMenu.Root>
			</div>
		</div>
		{#if organization}
			<button
				type="button"
				aria-label="Add folder"
				title="New folder"
				data-testid="sidebar-add-folder"
				class="flex size-8 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground coarse:size-11"
				onclick={() => (creatingIn = { parentId: null })}
			>
				<FolderPlus class="size-4" />
			</button>
		{/if}
	</div>
	{#if hasKindFilter}
		<div
			role="group"
			aria-label="Session type filter"
			data-testid="session-kind-chips"
			class="mb-1 flex flex-wrap items-center gap-1"
		>
			{#each sessionKindFilter.kinds as kind (kind)}
				{@const choice = kindChoice(kind)}
				<button
					type="button"
					aria-label={`Remove ${choice.label} filter`}
					data-testid={`kind-chip-${kind}`}
					class="flex items-center gap-1 rounded-md border bg-background py-0.5 pr-1 pl-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground coarse:min-h-9"
					onclick={() => {
						sessionKindFilter.toggle(kind);
						walked = null;
					}}
				>
					<choice.icon aria-hidden="true" class="size-3" />
					{choice.label}
					<X aria-hidden="true" class="size-3" />
				</button>
			{/each}
			<button
				type="button"
				aria-label="Clear all filters"
				data-testid="session-kind-clear"
				class="rounded-md px-1.5 py-0.5 text-xs text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground coarse:min-h-9"
				onclick={clearFilters}
			>
				Clear
			</button>
		</div>
	{/if}
	{#if pinnedRows.length > 0}
		<section
			aria-label="Pinned sessions"
			data-testid="sidebar-pinned"
			class="mb-1.5 flex flex-col gap-px"
		>
			<div class="flex items-center gap-1.5 px-2 py-1 text-xs font-medium text-muted-foreground">
				<Pin aria-hidden="true" class="size-3" />
				<span>Pinned</span>
			</div>
			{#each pinnedRows as session (`pinned:${session.id}`)}
				{@render sessionRow(
					session,
					0,
					organization ? placedFolderId(organization, session.id) : null,
					`pinned:${session.id}`,
					false
				)}
			{/each}
			<div aria-hidden="true" class="mx-2 mt-1.5 border-b border-sidebar-border/70"></div>
		</section>
	{/if}
	{#if creatingIn?.parentId === null}
		<NewFolderRow
			depth={0}
			oncreate={(name) => createFolder(null, name)}
			ondone={() => (creatingIn = null)}
		/>
	{/if}
	{#if !treeRows.length && !pinnedRows.length && !archiveRows.length && !rows.error}
		<div
			data-testid="session-list-empty"
			class="flex flex-col items-start gap-1.5 px-2.5 py-3 text-xs text-muted-foreground"
		>
			<p>
				{searching && hasKindFilter
					? 'No matching sessions for these filters'
					: searching
						? 'No sessions match'
						: rows.rows.length
							? 'No sessions of these types'
							: 'No sessions yet'}
			</p>
			{#if searching || hasKindFilter}
				<div class="flex flex-wrap items-center gap-1">
					{#if searching && hasKindFilter}
						<Button
							variant="ghost"
							size="xs"
							data-testid="session-empty-clear-all"
							class="text-foreground/80"
							onclick={() => {
								setQuery('');
								clearFilters();
							}}
						>
							Clear search & filters
						</Button>
					{:else if searching}
						<Button
							variant="ghost"
							size="xs"
							data-testid="session-empty-clear-search"
							class="text-foreground/80"
							onclick={() => {
								setQuery('');
								search?.focus();
							}}
						>
							Clear search
						</Button>
					{:else if hasKindFilter}
						<Button
							variant="ghost"
							size="xs"
							data-testid="session-empty-clear-filters"
							class="text-foreground/80"
							onclick={clearFilters}
						>
							Clear filters
						</Button>
					{/if}
				</div>
			{/if}
		</div>
	{/if}
	{#each treeRows as row (row.type === 'folder' ? `folder:${row.folder.id}` : `tree:${row.session.id}`)}
		{#if row.type === 'folder'}
			<SidebarFolderRow
				{...drop.props(row.folder.id)}
				folder={row.folder}
				depth={row.depth}
				open={row.open}
				dropActive={drop.target === row.folder.id}
				renaming={renamingFolder === row.folder.id}
				{draggable}
				canDelete={folders.directory !== undefined}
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
			{@render sessionRow(row.session, row.depth, row.parentId, `tree:${row.session.id}`, true)}
		{/if}
	{/each}
	{#if archiveRows.length}
		<section
			class="mt-1.5 border-t border-sidebar-border pt-1.5"
			aria-label="Archived sessions"
			data-testid="sidebar-archive"
		>
			<button
				bind:this={archiveButton}
				type="button"
				aria-expanded={archiveOpen}
				title="Archived on this device"
				class="flex min-h-8 w-full items-center gap-2 rounded-md px-2 text-[13px] text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground coarse:min-h-11"
				onclick={() => {
					archiveOpen = !archiveOpen;
					walked = null;
				}}
			>
				<Archive class="size-4" aria-hidden="true" />
				Archived
				<span class="ml-auto text-xs tabular-nums">{archiveRows.length}</span>
				<ChevronRight class={cn('size-3.5', archiveOpen && 'rotate-90')} aria-hidden="true" />
			</button>
			{#if archiveOpen}
				{#each archiveRows as session (session.id)}
					{@render sessionRowContent(
						session,
						0,
						organization ? placedFolderId(organization, session.id) : null,
						`archive:${session.id}`
					)}
				{/each}
			{/if}
		</section>
	{/if}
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
{#if deletingFolder}
	{@const target = deletingFolder}
	<DeleteFolderDialog
		folder={target.folder}
		scope={target.scope}
		parentName={target.parentName}
		hasSyllabus={target.hasSyllabus}
		hasInstructions={target.hasInstructions}
		hasAttachedFiles={target.hasAttachedFiles}
		onconfirm={(mode) =>
			finishFolderDelete(target.folder.id, mode, target.scope, target.hasSyllabus)}
		onclose={() => {
			for (const chatId of target.scope.chat_ids) unmarkLeaving(chatId);
			deletingFolder = null;
		}}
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
