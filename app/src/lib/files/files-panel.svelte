<script lang="ts">
	import { tick } from 'svelte';
	import {
		FilePlus,
		FolderOpen,
		FolderPlus,
		FolderTree,
		RefreshCw,
		Plus,
		FilePenLine
	} from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import DocumentTabs from './document-tabs.svelte';
	import CodeViewer from './code-viewer.svelte';
	import FileTree from './file-tree.svelte';
	import ImageViewer from './image-viewer.svelte';
	import MarkdownViewer from './markdown-viewer.svelte';
	import PdfViewer from './pdf-viewer.svelte';
	import FileSelectionAsk from './file-selection-ask.svelte';
	import { fileName, previewKindFromPath } from './preview.js';
	import { SIDE_CHAT_LATER, sideSource } from './file-selection.js';
	import { TEXT_ONLY_NOTICE } from '#lib/session/composer-images.svelte.js';
	import type { SessionFilesController } from './store.svelte.js';

	import type { FileReference } from '#lib/api/client.js';
	import type { AttachImagesResult } from '#lib/plugins/types.js';

	const REFRESH_EVENTS = [
		'verstehen:folder-files-changed',
		'verstehen:graph-changed',
		'verstehen:sessions-changed'
	];

	let {
		files,
		emptyMessage = 'Attach a folder or file to read it here beside the lesson. Your tutor can read it too.',
		canAsk = false,
		askDisabledReason = 'Max 5 quotes',
		canSideChat = false,
		askAcceptsImages = true,
		sideChatAcceptsImages = true,
		onask,
		onsidechat,
		onaskarea,
		onsidechatarea,
		oneditnote
	}: {
		files: SessionFilesController;
		emptyMessage?: string;
		canAsk?: boolean;
		askDisabledReason?: string;
		canSideChat?: boolean;
		/** Whether the model behind each action takes pictures. */
		askAcceptsImages?: boolean;
		sideChatAcceptsImages?: boolean;
		onask?: (reference: FileReference) => void;
		onsidechat?: (quote: string) => void;
		onaskarea?: (reference: FileReference, picture: File) => AttachImagesResult;
		onsidechatarea?: (quote: string, picture: File) => AttachImagesResult;
		/** Opens a Markdown file in Notes; the Files viewer stays read-only. */
		oneditnote?: (path: string) => void;
	} = $props();
	let documentEl = $state<HTMLElement | null>(null);
	const active = $derived(files.tabs.find((tab) => tab.path === files.activePath));
	const activeKind = $derived(active ? previewKindFromPath(active.path) : undefined);
	const imagesReason = (accepted: boolean) => (accepted ? undefined : TEXT_ONLY_NOTICE);
	const askAreaReason = $derived(canAsk ? imagesReason(askAcceptsImages) : askDisabledReason);
	const sideChatAreaReason = $derived(
		canSideChat ? imagesReason(sideChatAcceptsImages) : SIDE_CHAT_LATER
	);
	let panelWidth = $state(0);
	const narrow = $derived(panelWidth < 560);

	const showTree = $derived(!active || (narrow ? files.narrowTreeOpen : files.treeOpen));
	let tree = $state<HTMLElement>();
	let documents = $state<DocumentTabs>();
	$effect.pre(() => {
		if (!showTree && tree?.contains(document.activeElement))
			void tick().then(() => documents?.focusActive());
	});
	const citation = (path: string, page: number): FileReference => ({
		path,
		name: fileName(path),
		page,
		quote: null
	});
	async function attach(kind: 'folder' | 'file') {
		const count = files.attachments.length;
		if (kind === 'folder') await files.attachFolder();
		else await files.attachFiles();
		if (files.attachments.length > count && !showTree) toggleTree();
	}
	function toggleTree() {
		if (narrow) files.narrowTreeOpen = !showTree;
		else files.setTreeOpen(!files.treeOpen);
	}
	const empty = $derived(
		files.loaded && !files.attachments.length && !files.inherited.length && !files.tabs.length
	);

	$effect(() => {
		void files.refresh();
		const refresh = () => void files.refresh();
		for (const name of REFRESH_EVENTS) window.addEventListener(name, refresh);
		return () => {
			for (const name of REFRESH_EVENTS) window.removeEventListener(name, refresh);
		};
	});
</script>

<div
	bind:clientWidth={panelWidth}
	class="@container flex h-full min-h-0 flex-col"
	data-testid="files-panel"
>
	{#if !empty}
		<div
			class="flex shrink-0 items-center gap-1 border-b bg-sidebar/40 px-1.5 py-0.5 text-muted-foreground coarse:py-1"
			data-testid="files-toolbar"
		>
			{#if active}
				<Button
					variant={showTree ? 'secondary' : 'ghost'}
					size="icon-sm"
					class="size-7"
					aria-label="Toggle file tree"
					title={showTree ? 'Hide file tree' : 'Browse files'}
					aria-pressed={showTree}
					onclick={toggleTree}
				>
					<FolderTree aria-hidden="true" />
				</Button>
			{/if}
			{#if files.tabs.length}
				<DocumentTabs
					bind:this={documents}
					kind="file"
					inline
					tabs={files.tabs}
					activePath={files.activePath}
					onactivate={(path) => files.setActiveTab(path)}
					onclose={(path) => files.closeTab(path)}
				/>
			{:else}
				<span class="min-w-0 flex-1"></span>
			{/if}
			<div class="flex shrink-0 items-center gap-0.5">
				{#if active && activeKind === 'markdown' && oneditnote}
					<Button
						variant="ghost"
						size="xs"
						title="Edit in Notes"
						class="h-7 px-2 text-xs coarse:h-10"
						onclick={() => oneditnote?.(active!.path)}
					>
						<FilePenLine aria-hidden="true" /><span class="@max-md:sr-only">Edit in Notes</span>
					</Button>
				{/if}
				<DropdownMenu.Root>
					<DropdownMenu.Trigger>
						{#snippet child({ props })}
							<Button
								{...props}
								variant="ghost"
								size={files.tabs.length ? 'icon-sm' : 'xs'}
								class={files.tabs.length ? 'size-7' : 'h-7 gap-1 px-2 text-xs coarse:h-10'}
								disabled={files.busy}
								aria-label="Attach to Files"
								title="Attach a file or folder"
							>
								<Plus aria-hidden="true" />{#if !files.tabs.length}Attach{/if}
							</Button>
						{/snippet}
					</DropdownMenu.Trigger>
					<DropdownMenu.Content align="end">
						<DropdownMenu.Item onclick={() => void attach('file')}>
							<FilePlus />Attach file…
						</DropdownMenu.Item>
						<DropdownMenu.Item onclick={() => void attach('folder')}>
							<FolderPlus />Attach folder…
						</DropdownMenu.Item>
					</DropdownMenu.Content>
				</DropdownMenu.Root>
				<Button
					variant="ghost"
					size="icon-sm"
					class="size-7"
					aria-label="Refresh files"
					title="Refresh files from disk"
					disabled={files.busy || files.refreshing}
					onclick={() => void files.refreshAll()}
				>
					<RefreshCw class={files.refreshing ? 'animate-spin' : ''} aria-hidden="true" />
				</Button>
			</div>
		</div>
	{/if}
	{#if files.error}
		<p
			role="alert"
			class="shrink-0 border-b bg-destructive/10 px-3 py-1.5 text-xs text-destructive"
		>
			{files.error}
		</p>
	{/if}
	{#if files.notice}
		<div
			role="status"
			class="flex shrink-0 items-center gap-2 border-b bg-muted/50 px-3 py-1.5 text-xs"
			data-testid="files-notice"
		>
			<span class="min-w-0 flex-1">{files.notice}</span>
			<Button variant="ghost" size="xs" onclick={() => files.dismissNotice()}>Dismiss</Button>
		</div>
	{/if}
	{#if empty}
		<div
			class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
			data-testid="files-empty"
		>
			<FolderOpen class="size-6 text-muted-foreground" aria-hidden="true" />
			<p class="max-w-xs text-sm text-muted-foreground">
				{emptyMessage}
			</p>
			<div class="flex flex-wrap justify-center gap-2">
				<Button
					variant="outline"
					size="sm"
					disabled={files.busy}
					onclick={() => void attach('file')}
				>
					<FilePlus aria-hidden="true" />Attach file
				</Button>
				<Button
					variant="outline"
					size="sm"
					disabled={files.busy}
					onclick={() => void attach('folder')}
				>
					<FolderPlus aria-hidden="true" />Attach folder
				</Button>
			</div>
		</div>
	{:else}
		<div class="flex min-h-0 flex-1 @max-[560px]:flex-col">
			{#if showTree}
				<aside
					bind:this={tree}
					class="shrink-0 overflow-auto bg-sidebar/60 @max-[560px]:border-b @min-[560px]:w-[clamp(12rem,26%,17rem)] @min-[560px]:border-r"
					style:max-height={narrow && active ? '45%' : undefined}
					style:flex-grow={narrow && !active ? 1 : undefined}
				>
					<FileTree {files} {oneditnote} />
				</aside>
			{/if}
			<section
				bind:this={documentEl}
				class="min-h-0 min-w-0 flex-1"
				class:hidden={narrow && !active}
				aria-label="Document"
			>
				{#if active}
					{#key `${active.path}\0${files.reloadToken}`}
						{@const kind = previewKindFromPath(active.path)}
						{@const close = () => files.closeTab(active.path)}
						{@const update = (position: object) => files.updateTabPosition(active.path, position)}
						{#if kind === 'markdown'}
							<MarkdownViewer
								reloadToken={files.reloadToken}
								sessionId={files.sessionId}
								ownerKind={files.owner.kind}
								path={active.path}
								scrollTop={active.scroll_top}
								onstatechange={update}
								onclose={close}
							/>
						{:else if kind === 'code'}
							<CodeViewer
								sessionId={files.sessionId}
								ownerKind={files.owner.kind}
								path={active.path}
								scrollTop={active.scroll_top}
								onstatechange={update}
								onclose={close}
							/>
						{:else if kind === 'image'}
							<ImageViewer
								reloadToken={files.reloadToken}
								sessionId={files.sessionId}
								ownerKind={files.owner.kind}
								path={active.path}
								onclose={close}
							/>
						{:else if kind === 'pdf'}
							<PdfViewer
								reloadToken={files.reloadToken}
								sessionId={files.sessionId}
								ownerKind={files.owner.kind}
								path={active.path}
								page={active.page}
								zoom={active.zoom}
								place={files.placeOf(active.path)}
								onplacechange={(place) => files.keepPlace(active.path, place)}
								jumpToken={files.jump?.path === active.path ? files.jump.token : 0}
								onstatechange={update}
								onclose={close}
								canAskPage={canAsk}
								onaskpage={onask ? (page) => onask(citation(active.path, page)) : undefined}
								{askAreaReason}
								{sideChatAreaReason}
								onaskarea={onaskarea
									? (picture, page) => onaskarea(citation(active.path, page), picture)
									: undefined}
								onsidechatarea={onsidechatarea
									? (picture, page) =>
											onsidechatarea(sideSource(fileName(active.path), page), picture)
									: undefined}
							/>
						{:else}
							<p
								class="flex h-full items-center justify-center p-6 text-center text-sm text-muted-foreground"
								data-testid="file-unsupported"
							>
								Preview not supported for this file type.
							</p>
						{/if}
					{/key}
				{:else}
					<p class="flex h-full items-center justify-center p-6 text-sm text-muted-foreground">
						Select a file to preview it here.
					</p>
				{/if}
			</section>
			{#if active && activeKind && ['pdf', 'markdown', 'code'].includes(activeKind) && onask && onsidechat}
				<FileSelectionAsk
					viewport={documentEl}
					path={active.path}
					kind={activeKind}
					{canAsk}
					{askDisabledReason}
					{canSideChat}
					{onask}
					{onsidechat}
				/>
			{/if}
		</div>
	{/if}
</div>
