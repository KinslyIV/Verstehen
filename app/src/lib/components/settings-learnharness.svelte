<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import {
		getLearnHarnessDefaults,
		previewLearnHarness,
		applyLearnHarness,
		pickSessionFolder,
		type TransferPreview,
		type TransferResult
	} from '#lib/api/client.js';

	let folder = $state('');
	let direction = $state<'import' | 'export'>('import');
	let preview = $state<TransferPreview | null>(null);
	let result = $state<TransferResult | null>(null);
	let selected = $state<string[]>([]);
	let prompts = $state<string[]>([]);
	let overwrite = $state<Record<string, string>>({});
	let busy = $state(false);
	let error = $state<string | null>(null);
	let confirming = $state(false);
	let graph = $state(true);
	let notes = $state(false);

	onMount(() => {
		getLearnHarnessDefaults()
			.then((value) => {
				folder = value.folder;
			})
			.catch(showError);
	});
	function showError(cause: unknown) {
		error = cause instanceof Error ? cause.message : String(cause);
	}
	function reset() {
		preview = null;
		result = null;
		confirming = false;
		error = null;
	}
	async function chooseFolder() {
		try {
			const path = await pickSessionFolder();
			if (path) {
				folder = path;
				reset();
			}
		} catch (cause) {
			showError(cause);
		}
	}
	async function loadPreview() {
		busy = true;
		error = null;
		result = null;
		confirming = false;
		try {
			preview = await previewLearnHarness({ folder, direction });
			selected = preview.sessions.filter((row) => row.checked).map((row) => row.id);
			prompts = preview.prompts.filter((row) => row.checked).map((row) => row.key);
			overwrite = {};
		} catch (cause) {
			preview = null;
			showError(cause);
		} finally {
			busy = false;
		}
	}
	function toggleSession(id: string, checked: boolean) {
		selected = checked ? [...selected, id] : selected.filter((value) => value !== id);
		if (!checked) {
			const next = { ...overwrite };
			delete next[id];
			overwrite = next;
		}
		confirming = false;
	}
	function chooseOverwrite(id: string, target: string) {
		const next = { ...overwrite };
		if (target) {
			next[id] = target;
			if (!selected.includes(id)) selected = [...selected, id];
		} else {
			delete next[id];
		}
		overwrite = next;
		confirming = false;
	}
	async function apply() {
		if (!preview) return;
		busy = true;
		error = null;
		try {
			result = await applyLearnHarness({
				direction: preview.direction,
				folder: preview.folder,
				fingerprint: preview.fingerprint,
				sessions: selected,
				prompts,
				overwrite,
				graph,
				notes
			});
			preview = null;
			confirming = false;
		} catch (cause) {
			showError(cause);
			if (cause instanceof Error && cause.message.includes('Reload the preview')) {
				await loadPreview();
				error = 'The source or destination changed. Review the refreshed preview.';
			}
		} finally {
			busy = false;
		}
	}
</script>

<div class="mt-6 space-y-5" data-testid="settings-learnharness">
	<p class="text-sm text-muted-foreground">
		Move Teaching and Practice sessions between Verstehen and LearnHarness 0.9.3. Review each
		session before confirming. A backup is saved before writing.
	</p>
	<div class="flex gap-2" role="group" aria-label="Transfer direction">
		{#each ['import', 'export'] as value (value)}
			<Button
				variant={direction === value ? 'secondary' : 'outline'}
				disabled={busy}
				onclick={() => {
					direction = value as 'import' | 'export';
					notes = false;
					reset();
				}}
			>
				{value === 'import' ? 'Import' : 'Export'}
			</Button>
		{/each}
	</div>
	<div class="space-y-2">
		<label for="learnharness-folder" class="text-sm font-medium">LearnHarness data folder</label>
		<div class="flex gap-2">
			<input
				id="learnharness-folder"
				class="min-w-0 flex-1 rounded-md border bg-background px-3 py-2 text-sm"
				bind:value={folder}
				oninput={reset}
				disabled={busy}
			/>
			<Button variant="outline" onclick={chooseFolder} disabled={busy}>Choose folder</Button>
		</div>
	</div>
	<Button onclick={loadPreview} disabled={busy || !folder}>Preview {direction}</Button>
	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
	{#if preview}
		<div class="space-y-3" data-testid="transfer-preview">
			{#each preview.warnings as warning (warning)}<p class="text-sm text-muted-foreground">
					{warning}
				</p>{/each}
			<label class="flex items-start gap-3 rounded-lg border p-3 text-sm">
				<input
					type="checkbox"
					bind:checked={graph}
					onchange={() => {
						confirming = false;
					}}
					disabled={busy}
				/>
				<span>
					<span class="font-medium">Knowledge graph and folders</span><span
						class="mt-1 block text-muted-foreground"
					>
						Includes knowledge from sessions left out of this transfer.
					</span>
				</span>
			</label>
			<label class="flex items-start gap-3 rounded-lg border p-3 text-sm">
				<input
					type="checkbox"
					bind:checked={notes}
					onchange={() => {
						confirming = false;
					}}
					disabled={busy}
				/>
				<span>
					<span class="font-medium">Notes</span><span class="mt-1 block text-muted-foreground">
						Copies each selected session's note. Existing text is kept.
					</span>
				</span>
			</label>
			{#if notes}
				{#each preview.note_warnings as warning (warning)}<p class="text-sm text-muted-foreground">
						{warning}
					</p>{/each}
			{/if}
			{#each preview.sessions as row (row.id)}
				<div class="space-y-2 rounded-lg border p-3">
					<label class="flex items-start gap-3 text-sm">
						<input
							type="checkbox"
							aria-label={`Include ${row.title}`}
							checked={selected.includes(row.id)}
							disabled={busy || row.action === 'unavailable'}
							onchange={(event) => toggleSession(row.id, event.currentTarget.checked)}
						/>
						<span>
							<span class="font-medium">{row.title}</span><span class="ml-2 text-muted-foreground">
								{row.label}
							</span>
							{#if row.target_title !== row.title}<span class="mt-1 block text-muted-foreground">
									{row.target_title}
								</span>{/if}
							{#if row.reason}<span class="mt-1 block text-muted-foreground">
									{row.reason}
								</span>{/if}
						</span>
					</label>
					{#if direction === 'export' && row.overwrite_candidates?.length}
						<label class="block text-sm">
							Action for {row.title}
							<select
								class="mt-1 block w-full rounded-md border bg-background p-2"
								aria-label={`Action for ${row.title}`}
								value={overwrite[row.id] ?? ''}
								onchange={(event) => chooseOverwrite(row.id, event.currentTarget.value)}
								disabled={busy}
							>
								<option value="">
									{row.action === 'ahead' ? 'Skip: LearnHarness is ahead' : 'Create a copy'}
								</option>
								{#each row.overwrite_candidates as candidate (candidate.id)}
									<option value={candidate.id}>
										Overwrite {candidate.title} ({candidate.messages} messages, {candidate.id})
									</option>
								{/each}
							</select>
						</label>
						{#if notes && row.overwrite_candidates.find((candidate) => candidate.id === overwrite[row.id])?.note_warning}
							<p class="text-sm text-muted-foreground">
								{row.overwrite_candidates.find((candidate) => candidate.id === overwrite[row.id])
									?.note_warning}
							</p>
						{/if}
					{/if}
				</div>
			{/each}
			{#if preview.prompts.length}<h3 class="text-sm font-medium">Prompt overrides</h3>{/if}
			{#each preview.prompts as prompt (prompt.key)}
				<div class="rounded-lg border p-3 text-sm">
					<label class="flex gap-2">
						<input
							type="checkbox"
							value={prompt.key}
							bind:group={prompts}
							disabled={busy}
							onchange={() => {
								confirming = false;
							}}
						/>{prompt.key}
					</label>
					{#if prompt.destination !== null}<p class="mt-2 text-muted-foreground">
							Selecting this override replaces the destination text.
						</p>{/if}
					<details class="mt-2">
						<summary>Compare prompt text</summary>
						<p class="mt-2 font-medium">Incoming</p>
						<pre class="overflow-auto text-xs whitespace-pre-wrap">{prompt.incoming}</pre>
						<p class="mt-2 font-medium">Destination</p>
						<pre class="overflow-auto text-xs whitespace-pre-wrap">{prompt.destination ??
								'(new)'}</pre>
					</details>
				</div>
			{/each}
			{#if confirming}
				<div
					class="space-y-3 rounded-lg border p-3 text-sm"
					role="group"
					aria-label="Confirm transfer"
				>
					<p>
						Apply {direction} to {selected.length} selected sessions and {prompts.length} prompt overrides{graph
							? ', plus the knowledge graph and folders'
							: ''}?
						{Object.keys(overwrite).length
							? `${Object.keys(overwrite).length} destination sessions will be overwritten.`
							: 'Existing destination messages are kept.'} The backup path will appear below.
					</p>
					<Button onclick={apply} disabled={busy}>Confirm {direction}</Button>
					<Button
						variant="ghost"
						onclick={() => {
							confirming = false;
						}}
						disabled={busy}
					>
						Cancel
					</Button>
				</div>
			{:else}
				<Button
					onclick={() => {
						confirming = true;
					}}
					disabled={busy || (!selected.length && !prompts.length && !graph)}
				>
					Apply selected
				</Button>
			{/if}
		</div>
	{/if}
	{#if result}
		<div role="status" class="space-y-2 rounded-lg border p-3 text-sm">
			<p>Transfer complete: {result.sessions} {result.sessions === 1 ? 'session' : 'sessions'}.</p>
			<p>
				{result.added} added · {result.extended} extended · {result.copied} copied · {result.overwritten}
				overwritten · {result.unchanged} unchanged
			</p>
			<p class="break-all">Backup: {result.backup_path}</p>
			{#each result.warnings as warning (warning)}<p class="text-muted-foreground">
					{warning}
				</p>{/each}
		</div>
	{/if}
</div>
