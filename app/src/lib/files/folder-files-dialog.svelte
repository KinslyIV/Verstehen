<script lang="ts">
	import { Folder, LoaderCircle, TriangleAlert, Unlink } from '@lucide/svelte';
	import {
		attachFolderFiles,
		detachFolderFile,
		getFolderFiles,
		pickSessionFiles,
		pickSessionFolder,
		type AttachedItem
	} from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import CopyPathButton from './copy-path-button.svelte';
	import FileIcon from './file-icon.svelte';

	let { folder, onclose }: { folder: { id: string; name: string }; onclose: () => void } = $props();
	let items = $state.raw<AttachedItem[]>();
	let busy = $state(false);
	let error = $state<string>();
	let loadFailed = $state(false);

	const messageOf = (cause: unknown) => (cause instanceof Error ? cause.message : String(cause));

	async function change(action: () => Promise<{ attachments: AttachedItem[] }>) {
		busy = true;
		error = undefined;
		try {
			items = (await action()).attachments;
			window.dispatchEvent(
				new CustomEvent('verstehen:folder-files-changed', { detail: folder.id })
			);
		} catch (cause) {
			error = messageOf(cause);
		} finally {
			busy = false;
		}
	}

	const attachFolder = () =>
		change(async () => {
			const path = await pickSessionFolder();
			return path ? attachFolderFiles(folder.id, [path]) : { attachments: items ?? [] };
		});

	const attachFiles = () =>
		change(async () => {
			const paths = await pickSessionFiles();
			return paths.length ? attachFolderFiles(folder.id, paths) : { attachments: items ?? [] };
		});

	function load() {
		loadFailed = false;
		error = undefined;
		getFolderFiles(folder.id).then(
			(state) => (items = state.attachments),
			(cause) => {
				error = messageOf(cause);
				loadFailed = true;
			}
		);
	}

	$effect(load);
</script>

<Dialog.Root open onOpenChange={(open) => !open && onclose()}>
	<Dialog.Content
		class="sm:max-w-lg"
		aria-label="Files of {folder.name}"
		data-testid="folder-files-dialog"
	>
		<Dialog.Header>
			<Dialog.Title class="truncate text-base font-medium">{folder.name}</Dialog.Title>
			<Dialog.Description>
				Sessions in this folder and its subfolders can read these.
			</Dialog.Description>
		</Dialog.Header>
		{#if error}
			<p role="alert" class="rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">
				{error}
			</p>
		{/if}
		<ul class="flex max-h-72 flex-col gap-1 overflow-y-auto" data-testid="folder-files-list">
			{#if items === undefined && loadFailed}
				<li class="py-1">
					<Button variant="outline" size="sm" onclick={load}>Retry</Button>
				</li>
			{:else if items === undefined}
				<li class="flex items-center gap-1.5 py-2 text-xs text-muted-foreground">
					<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Loading…
				</li>
			{:else}
				{#each items as item (item.path)}
					<li
						class="group flex min-h-11 items-center gap-2.5 rounded-md px-2 py-1.5 transition-colors hover:bg-accent/70"
						data-testid="folder-file-item"
					>
						{#if item.kind === 'folder'}
							<Folder class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
						{:else}
							<FileIcon kind={item.preview} />
						{/if}
						<span class="min-w-0 flex-1">
							<span class="block truncate text-[13px] leading-5 font-medium">{item.name}</span>
							<span class="block truncate text-xs text-muted-foreground" title={item.path}>
								{item.path}
							</span>
						</span>
						{#if !item.exists}
							<span
								class="flex shrink-0 items-center gap-1 px-1 text-xs text-destructive"
								title="Missing on disk"
							>
								<TriangleAlert class="size-3.5 shrink-0" aria-hidden="true" />
								<span>Missing</span>
							</span>
						{/if}
						<div class="flex shrink-0 items-center gap-0.5">
							<CopyPathButton path={item.path} name={item.name} class="hover:bg-background/80" />
							<button
								type="button"
								class="inline-flex size-8 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none disabled:pointer-events-none disabled:opacity-40 coarse:size-11"
								aria-label="Detach {item.name}"
								title="Detach"
								disabled={busy}
								onclick={() => void change(() => detachFolderFile(folder.id, item.path))}
							>
								<Unlink class="size-4" aria-hidden="true" />
							</button>
						</div>
					</li>
				{:else}
					<li class="py-3 text-[13px] text-muted-foreground">Nothing attached yet.</li>
				{/each}
			{/if}
		</ul>
		<Dialog.Footer>
			<Button
				variant="outline"
				size="sm"
				disabled={busy || items === undefined}
				onclick={() => void attachFolder()}
			>
				+ Folder
			</Button>
			<Button
				variant="outline"
				size="sm"
				disabled={busy || items === undefined}
				onclick={() => void attachFiles()}
			>
				+ File
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
