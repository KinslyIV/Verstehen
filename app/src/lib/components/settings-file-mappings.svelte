<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import { onMount } from 'svelte';
	import {
		addFileMapping,
		browseServerFolders,
		listFileMappings,
		removeFileMapping,
		type FileMapping,
		type FolderListing
	} from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import SettingsSyncField from './settings-sync-field.svelte';

	let { readonly = false }: { readonly?: boolean } = $props();
	let mappings = $state<FileMapping[]>([]);
	let laptop = $state('');
	let server = $state('');
	let folders = $state<FolderListing>();
	let browserOpen = $state(false);
	let busy = $state(false);
	let loaded = $state(false);
	let error = $state('');
	let browseError = $state('');

	let pendingLoad: AbortController | undefined;

	async function load() {
		pendingLoad?.abort(ABORTED);
		const request = new AbortController();
		pendingLoad = request;
		try {
			const next = await listFileMappings(request.signal);
			if (!request.signal.aborted) mappings = next;
		} catch (cause) {
			if (!request.signal.aborted) {
				error = cause instanceof Error ? cause.message : 'Could not load mapped folders.';
			}
		} finally {
			if (!request.signal.aborted) loaded = true;
		}
	}

	onMount(() => {
		const refresh = () => {
			if (!busy) void load();
		};
		refresh();
		window.addEventListener('verstehen:mappings-changed', refresh);
		return () => {
			pendingLoad?.abort(ABORTED);
			window.removeEventListener('verstehen:mappings-changed', refresh);
		};
	});

	async function change(mapping?: FileMapping) {
		pendingLoad?.abort(ABORTED);
		busy = true;
		error = '';
		try {
			if (mapping) {
				await removeFileMapping(mapping.id);
				mappings = mappings.filter((item) => item.id !== mapping.id);
			} else {
				const added = await addFileMapping({
					laptop_root: laptop.trim(),
					server_root: server.trim()
				});
				mappings = [...mappings, added];
				laptop = '';
				server = '';
			}
		} catch (cause) {
			error = cause instanceof Error ? cause.message : 'Could not save mapped folders.';
		} finally {
			busy = false;
		}
	}

	async function browse(path: string) {
		busy = true;
		browseError = '';
		try {
			folders = await browseServerFolders(path);
		} catch (cause) {
			browseError = cause instanceof Error ? cause.message : 'Could not open that folder.';
		} finally {
			busy = false;
		}
	}
</script>

<section aria-label="Mapped folders" class="space-y-4 rounded-xl border bg-card p-4">
	<div>
		<h3 class="text-sm font-medium">Mapped folders</h3>
		<p class="mt-1 text-xs text-muted-foreground">
			{#if readonly}
				Manage these folders from the connected laptop.
			{:else}
				Learning tools can read both mapped folders. Keep the same relative paths on both devices.
			{/if}
		</p>
	</div>
	{#if loaded && !mappings.length && !error}
		<p class="text-sm text-muted-foreground">No mapped folders.</p>
	{/if}
	{#each mappings as mapping (mapping.id)}
		<div class="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
			<dl class="min-w-0 space-y-1 text-xs">
				<div>
					<dt class="text-muted-foreground">Laptop</dt>
					<dd class="font-mono wrap-anywhere">{mapping.laptop_root}</dd>
				</div>
				<div>
					<dt class="text-muted-foreground">Server</dt>
					<dd class="font-mono wrap-anywhere">{mapping.server_root}</dd>
				</div>
			</dl>
			{#if !readonly}
				<Button
					size="sm"
					variant="outline"
					aria-label={`Remove mapping for ${mapping.laptop_root}`}
					disabled={busy}
					onclick={() => void change(mapping)}
				>
					Remove
				</Button>
			{/if}
		</div>
	{/each}
	{#if !readonly}
		<form
			class="space-y-3 border-t pt-3"
			onsubmit={(event) => {
				event.preventDefault();
				void change();
			}}
		>
			<div class="grid gap-3 sm:grid-cols-2">
				<SettingsSyncField
					id="mapped-laptop"
					label="Laptop folder path"
					bind:value={laptop}
					disabled={busy}
				/>
				<SettingsSyncField
					id="mapped-server"
					label="Server folder path"
					bind:value={server}
					disabled={busy}
				/>
			</div>
			<div class="flex flex-wrap gap-2">
				<Button
					type="button"
					size="sm"
					variant="outline"
					disabled={busy}
					onclick={() => {
						folders = undefined;
						browserOpen = true;
						void browse(server.trim());
					}}
				>
					Browse server folders
				</Button>
				<Button type="submit" size="sm" disabled={busy || !laptop.trim() || !server.trim()}>
					Add mapping
				</Button>
			</div>
		</form>
	{/if}
	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
</section>

<Dialog.Root bind:open={browserOpen}>
	<Dialog.Content class="sm:max-w-lg">
		<Dialog.Header>
			<Dialog.Title>Choose a server folder</Dialog.Title>
			<Dialog.Description class="font-mono wrap-anywhere">
				{folders?.path ?? 'Browse folders on the server.'}
			</Dialog.Description>
		</Dialog.Header>
		{#if browseError}<p role="alert" class="text-sm text-destructive">{browseError}</p>{/if}
		<div class="max-h-[45dvh] space-y-1 overflow-y-auto">
			{#if folders?.parent}
				<Button
					variant="ghost"
					size="sm"
					disabled={busy}
					onclick={() => void browse(folders?.parent ?? '')}
				>
					Parent folder
				</Button>
			{/if}
			{#each folders?.folders ?? [] as folder (folder)}
				<Button
					variant="ghost"
					size="sm"
					class="block h-auto w-full text-left wrap-anywhere whitespace-normal"
					disabled={busy}
					onclick={() => void browse(folder)}
				>
					{folder.split('/').at(-1)}
				</Button>
			{/each}
		</div>
		<Dialog.Footer>
			<Button size="sm" variant="outline" disabled={busy} onclick={() => void browse('')}>
				Home folder
			</Button>
			<Button
				size="sm"
				disabled={busy || !folders}
				onclick={() => {
					if (folders) server = folders.path;
					browserOpen = false;
				}}
			>
				Use this folder
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
