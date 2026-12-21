<script lang="ts">
	import { FilePlus, FolderOpen, FolderPlus, PanelLeft, RefreshCw, X } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { cn } from '#lib/utils.js';
	import CodeViewer from './code-viewer.svelte';
	import FileTree from './file-tree.svelte';
	import ImageViewer from './image-viewer.svelte';
	import MarkdownViewer from './markdown-viewer.svelte';
	import PdfViewer from './pdf-viewer.svelte';
	import FileSelectionAsk from './file-selection-ask.svelte';
	import { fileName, previewKindFromPath } from './preview.js';
	import type { SessionFilesController } from './store.svelte.js';

	import type { FileReference } from '#lib/api/client.js';

	const REFRESH_EVENTS = [
		'verstehen:folder-files-changed',
		'verstehen:graph-changed',
		'verstehen:sessions-changed'
	];

	let {
		files,
		emptyMessage = 'Attach a folder or file to read it here beside the lesson. Your tutor can read it too.',
		canAsk = false,
		askDisabledReason,
		canSideChat = false,
		onask,
		onsidechat,
		oneditnote
	}: {
		files: SessionFilesController;
		emptyMessage?: string;
		canAsk?: boolean;
		askDisabledReason?: string;
		canSideChat?: boolean;
		onask?: (reference: FileReference) => void;
		onsidechat?: (quote: string) => void;
		/** Opens a Markdown file in Notes; the Files viewer stays read-only. */
		oneditnote?: (path: string) => void;
	} = $props();
	let documentEl = $state<HTMLElement | null>(null);
	const active = $derived(files.tabs.find((tab) => tab.path === files.activePath));
	const activeKind = $derived(active ? previewKindFromPath(active.path) : undefined);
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

{#snippet attachButtons(variant: 'ghost' | 'outline', size: 'xs' | 'sm')}
	<Button {variant} {size} disabled={files.busy} onclick={() => void files.attachFolder()}>
		<FolderPlus aria-hidden="true" />{variant === 'ghost' ? 'Folder' : 'Attach folder'}
	</Button>
	<Button {variant} {size} disabled={files.busy} onclick={() => void files.attachFiles()}>
		<FilePlus aria-hidden="true" />{variant === 'ghost' ? 'File' : 'Attach file'}
	</Button>
{/snippet}

<div class="flex h-full min-h-0 flex-col" data-testid="files-panel">
	<div class="flex shrink-0 items-center gap-1 border-b px-2 py-1">
		<Button
			variant="ghost"
			size="icon-xs"
			aria-label="Toggle file tree"
			aria-pressed={files.treeOpen}
			onclick={() => files.setTreeOpen(!files.treeOpen)}
		>
			<PanelLeft aria-hidden="true" />
		</Button>
		{@render attachButtons('ghost', 'xs')}
		<Button
			class="ml-auto"
			variant="ghost"
			size="icon-xs"
			aria-label="Refresh files"
			title="Refresh files"
			disabled={files.busy || files.refreshing}
			onclick={() => void files.refreshAll()}
		>
			<RefreshCw class={files.refreshing ? 'animate-spin' : ''} aria-hidden="true" />
		</Button>
	</div>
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
	{#if files.tabs.length}
		<div
			role="tablist"
			aria-label="Open files"
			class="flex shrink-0 overflow-x-auto border-b"
			data-testid="file-tabs"
		>
			{#each files.tabs as tab (tab.path)}
				<div
					class={cn(
						'flex shrink-0 items-center border-r text-xs',
						tab.path === files.activePath ? 'bg-background' : 'bg-muted/30 text-muted-foreground'
					)}
				>
					<button
						type="button"
						role="tab"
						aria-selected={tab.path === files.activePath}
						title={tab.path}
						class="max-w-48 truncate py-1 pr-1 pl-2.5"
						onclick={() => files.setActiveTab(tab.path)}
					>
						{fileName(tab.path)}
					</button>
					<button
						type="button"
						class="mr-1 rounded-sm p-1 hover:bg-accent"
						aria-label="Close {fileName(tab.path)}"
						onclick={() => files.closeTab(tab.path)}
					>
						<X class="size-3" aria-hidden="true" />
					</button>
				</div>
			{/each}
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
				{@render attachButtons('outline', 'sm')}
			</div>
		</div>
	{:else}
		<div class="@container flex min-h-0 flex-1">
			{#if files.treeOpen}
				<aside class="w-36 shrink-0 overflow-y-auto border-r @sm:w-48">
					<FileTree {files} {oneditnote} />
				</aside>
			{/if}
			<section bind:this={documentEl} class="min-w-0 flex-1" aria-label="Document">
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
								jumpToken={files.jump?.path === active.path ? files.jump.token : 0}
								onstatechange={update}
								onclose={close}
								canAskPage={canAsk}
								onaskpage={onask
									? (page) =>
											onask({ path: active.path, name: fileName(active.path), page, quote: null })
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
						Open a file from the tree.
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
