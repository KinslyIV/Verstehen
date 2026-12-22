<script lang="ts">
	import SettingsSwitch from './settings-switch.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import type { FileAccess } from '#lib/api/client.js';
	import {
		composeAddFolder,
		composeFileRestriction,
		composeRemoveFolder,
		isFileAccessFolder,
		openFileAccess
	} from '#lib/teaching/file-access.js';

	let {
		fileAccess,
		configError,
		saving,
		onsave
	}: {
		fileAccess?: FileAccess;
		configError?: string | null;
		saving: boolean;
		onsave: (update: (policy: FileAccess) => FileAccess) => Promise<boolean>;
	} = $props();
	const policy = $derived(fileAccess ?? openFileAccess);
	const folders = $derived(policy.folders ?? []);
	const hint = $derived(
		!policy.restricted
			? 'Broad local source access, except protected locations'
			: folders.length
				? 'Only listed folders and subfolders.'
				: 'Restricted: no folders allowed. Add a folder to enable access.'
	);
	let folder = $state('');
	let error = $state<string>();

	async function add() {
		if (saving || !fileAccess) return;
		const input = folder;
		if (!isFileAccessFolder(input.trim())) {
			error = 'Enter an absolute path or ~/folder.';
			return;
		}
		if (await onsave((current) => composeAddFolder(current, input))) {
			folder = '';
			error = undefined;
		}
	}
</script>

<section
	data-testid="file-access-row"
	class="mt-4 space-y-3 rounded-xl border bg-card p-4"
	aria-labelledby="file-access"
>
	<div class="flex flex-wrap items-center justify-between gap-3">
		<div>
			<h3 id="file-access" class="text-sm font-medium">File access</h3>
			<p id="file-access-hint" class="text-sm text-muted-foreground">{hint}</p>
		</div>
		<label class="flex items-center gap-2 text-sm">
			Restrict to listed folders
			<SettingsSwitch
				checked={policy.restricted}
				disabled={saving || !fileAccess}
				aria-describedby="file-access-hint"
				onCheckedChange={(checked) =>
					void onsave((current) => composeFileRestriction(current, checked))}
			/>
		</label>
	</div>
	{#if configError}<p role="alert" class="text-sm text-destructive">{configError}</p>{/if}
	<form
		class="flex items-center gap-2"
		onsubmit={(event) => {
			event.preventDefault();
			void add();
		}}
	>
		<Input
			value={folder}
			aria-label="Allowed folder path"
			aria-invalid={!!error}
			placeholder="Absolute path or ~/folder"
			disabled={saving || !fileAccess}
			oninput={(event) => {
				folder = event.currentTarget.value;
				error = undefined;
			}}
		/>
		<Button type="submit" variant="outline" disabled={saving || !fileAccess || !folder.trim()}>
			Add folder
		</Button>
	</form>
	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
	{#if folders.length}
		<ul class="divide-y">
			{#each folders as entry (entry)}
				<li class="flex items-center justify-between gap-3 py-1 text-sm">
					<span class="min-w-0 truncate text-muted-foreground" title={entry}>{entry}</span>
					<Button
						variant="ghost"
						size="sm"
						aria-label={`Remove ${entry}`}
						disabled={saving}
						onclick={() => void onsave((current) => composeRemoveFolder(current, entry))}
					>
						Remove
					</Button>
				</li>
			{/each}
		</ul>
	{/if}
</section>
