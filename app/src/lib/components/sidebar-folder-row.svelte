<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { ChevronRight, Ellipsis, FolderIcon, FolderOpenIcon, ListTree } from '@lucide/svelte';
	import type { HTMLAttributes } from 'svelte/elements';
	import type { SourceFolder } from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import * as ContextMenu from '#lib/components/ui/context-menu/index.js';
	import EditableName from '#lib/graph/editable-name.svelte';
	import SourceDragRow from '#lib/graph/source-drag-row.svelte';
	import type { DraggedEntry } from '#lib/graph/source-organization.js';
	import { cn } from '#lib/utils.js';
	import { openRowMenu } from '#lib/components/row-menu.js';
	import { creatableKinds, type NewSessionMode } from './new-session-query.js';
	import SidebarGuides from './sidebar-guides.svelte';
	import { sidebarIndent } from './sidebar-indent.js';

	let {
		folder,
		depth,
		open,
		dropActive,
		renaming,
		draggable,
		canDelete,
		hasSyllabus = false,
		ontoggle,
		onrename,
		onrenamed,
		onstartrename,
		onnewsubfolder,
		onnewsession,
		onfiles,
		oninstructions,
		onsyllabus,
		ondelete,
		ondragitem,
		...rest
	}: HTMLAttributes<HTMLDivElement> & {
		folder: SourceFolder;
		depth: number;
		open: boolean;
		dropActive: boolean;
		renaming: boolean;
		draggable: boolean;
		/** Only a folder with no session or notes source anywhere below it can be deleted. */
		canDelete: boolean;
		hasSyllabus?: boolean;
		ontoggle: () => void;
		onrename: (name: string) => Promise<unknown>;
		onrenamed: () => void;
		onstartrename: () => void;
		onnewsubfolder: () => void;
		onnewsession: (mode: NewSessionMode) => void;
		onfiles: () => void;
		oninstructions: () => void;
		onsyllabus: () => void;
		ondelete: () => void;
		ondragitem: (item: DraggedEntry | undefined) => void;
	} = $props();

	const active = $derived(
		page.route.id === '/(lesson)/folder/[id]/syllabus' && page.params.id === folder.id
	);
	let menuOpen = $state(false);
</script>

<SourceDragRow
	{...rest}
	kind="folder"
	id={folder.id}
	name={folder.name}
	enabled={draggable && !renaming}
	{ondragitem}
	data-testid="sidebar-folder-row-{folder.id}"
	data-drop-active={dropActive}
	class={cn('rounded-lg transition-colors', dropActive && 'bg-accent/50')}
>
	<ContextMenu.Root bind:open={menuOpen}>
		<ContextMenu.Trigger
			class={cn(
				'relative block rounded-md transition-colors hover:bg-sidebar-accent/80',
				active && 'bg-sidebar-accent font-medium text-foreground'
			)}
		>
			<SidebarGuides {depth} />
			{#if renaming}
				<div
					class="flex min-h-8 items-center gap-0.5 py-1 pr-2 text-[13px] leading-5 coarse:min-h-11"
					style:padding-left={sidebarIndent(depth)}
				>
					<span class="flex size-6 shrink-0 items-center justify-center">
						<ChevronRight
							aria-hidden="true"
							class={cn('size-3.5 shrink-0 text-muted-foreground/65', open && 'rotate-90')}
						/>
					</span>
					<div class="flex min-w-0 flex-1 items-center gap-1.5 pl-0.5">
						<FolderIcon aria-hidden="true" class="size-3.5 shrink-0 text-muted-foreground/75" />
						<EditableName
							name={folder.name}
							initiallyEditing
							onsave={async (name) => {
								await onrename(name);
								onrenamed();
							}}
							bind:editing={() => true, (editing) => !editing && onrenamed()}
						/>
					</div>
				</div>
			{:else}
				<div class="group/folder flex min-h-8 items-center coarse:min-h-11">
					<button
						type="button"
						data-testid="sidebar-folder-{folder.id}"
						aria-expanded={open}
						title={folder.name}
						class={cn(
							'flex min-w-0 flex-1 items-center gap-1.5 py-1.5 pr-1 text-left text-[13px] leading-5 coarse:min-h-11',
							active
								? 'font-medium text-foreground'
								: 'font-medium text-sidebar-foreground group-hover/folder:text-foreground'
						)}
						style:padding-left={sidebarIndent(depth)}
						onclick={ontoggle}
					>
						<ChevronRight
							aria-hidden="true"
							class={cn(
								'size-3.5 shrink-0 text-muted-foreground/65 transition-transform',
								open && 'rotate-90'
							)}
						/>
						{#if open}<FolderOpenIcon
								aria-hidden="true"
								class={cn(
									'size-3.5 shrink-0',
									active ? 'text-foreground/80' : 'text-muted-foreground/75'
								)}
							/>{:else}<FolderIcon
								aria-hidden="true"
								class={cn(
									'size-3.5 shrink-0',
									active ? 'text-foreground/80' : 'text-muted-foreground/75'
								)}
							/>{/if}
						<span class="min-w-0 flex-1 truncate">{folder.name}</span>
					</button>
					<div class="mr-1 flex shrink-0 items-center gap-0.5">
						{#if hasSyllabus || active}
							<a
								href={resolve('/(lesson)/folder/[id]/syllabus', { id: folder.id })}
								aria-current={active ? 'page' : undefined}
								data-testid="sidebar-folder-syllabus-{folder.id}"
								aria-label="Open syllabus for {folder.name}"
								title="Open syllabus"
								class={cn(
									'flex size-7 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-background/60 hover:text-foreground coarse:size-10',
									active && 'bg-background/70 text-foreground'
								)}
							>
								<ListTree aria-hidden="true" class="size-3.5" />
							</a>
						{/if}
						<button
							type="button"
							aria-label={`More actions for ${folder.name}`}
							title="Folder actions"
							aria-haspopup="menu"
							aria-expanded={menuOpen}
							data-testid="sidebar-folder-menu-{folder.id}"
							class="flex size-7 shrink-0 items-center justify-center rounded-md text-muted-foreground opacity-0 transition-opacity group-focus-within/folder:opacity-100 group-hover/folder:opacity-100 hover:bg-background/60 hover:text-foreground focus-visible:opacity-100 aria-expanded:opacity-100 coarse:size-10 coarse:opacity-100"
							onclick={openRowMenu}
						>
							<Ellipsis class="size-3.5" />
						</button>
					</div>
				</div>
			{/if}
		</ContextMenu.Trigger>
		<ContextMenu.Content data-testid="folder-context-menu">
			<ContextMenu.Item onclick={onstartrename}>Rename</ContextMenu.Item>
			<ContextMenu.Sub>
				<ContextMenu.SubTrigger data-testid="folder-new-session">
					New session here
				</ContextMenu.SubTrigger>
				<ContextMenu.SubContent data-testid="folder-new-session-menu">
					{#each creatableKinds() as choice (choice.mode)}
						<ContextMenu.Item onclick={() => onnewsession(choice.mode)}>
							<choice.icon aria-hidden="true" class="size-3.5 text-muted-foreground" />
							{choice.label}
						</ContextMenu.Item>
					{/each}
				</ContextMenu.SubContent>
			</ContextMenu.Sub>
			<ContextMenu.Item onclick={onnewsubfolder}>New subfolder</ContextMenu.Item>
			<ContextMenu.Item data-testid="folder-menu-syllabus" onclick={onsyllabus}>
				Syllabus
			</ContextMenu.Item>
			<ContextMenu.Item onclick={oninstructions}>Instructions…</ContextMenu.Item>
			{#if clientMode() !== 'remote'}
				<ContextMenu.Item onclick={onfiles}>Files…</ContextMenu.Item>
			{/if}
			<ContextMenu.Separator />
			<ContextMenu.Item
				variant="destructive"
				disabled={!canDelete}
				title={canDelete ? undefined : 'Move its sessions and notes out first'}
				onclick={ondelete}
			>
				Delete
			</ContextMenu.Item>
		</ContextMenu.Content>
	</ContextMenu.Root>
</SourceDragRow>
