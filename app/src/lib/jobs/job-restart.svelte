<script lang="ts">
	import {
		ApiError,
		pickSessionFiles,
		restartJob,
		searchJobSources,
		type JobRecord
	} from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { jobTitle } from './jobs.js';

	let { sessionId, onchanged }: { sessionId: string; onchanged: () => Promise<void> } = $props();
	const remote = clientMode() === 'remote';
	let dialog = $state<HTMLDialogElement>();
	let uploadInput = $state<HTMLInputElement | null>(null);
	let job = $state<JobRecord>();
	let busy = $state(false);
	let missing = $state(false);
	let error = $state('');
	let confirmingSearch = $state(false);
	let path = $state('');
	let upload = $state<File>();
	let guidance = $state('');
	let candidates = $state<string[]>();

	export function show(record: JobRecord) {
		job = record;
		missing = false;
		confirmingSearch = false;
		error = '';
		path = '';
		clearUpload();
		guidance = '';
		candidates = undefined;
		dialog?.showModal();
	}

	function clearUpload() {
		upload = undefined;
		if (uploadInput) uploadInput.value = '';
	}

	async function restart() {
		if (!job?.id) return;
		busy = true;
		error = '';
		try {
			await restartJob(job.id, sessionId, upload ?? (path.trim() || undefined));
			dialog?.close();
		} catch (cause) {
			if (cause instanceof ApiError && cause.code === 'missing_source') missing = true;
			error = cause instanceof Error ? cause.message : 'Could not restart the job.';
		} finally {
			busy = false;
			await onchanged();
		}
	}

	async function pick() {
		busy = true;
		error = '';
		try {
			const files = await pickSessionFiles();
			if (files.length > 1) {
				error = 'Choose one file.';
				return;
			}
			const [selected] = files;
			if (selected) {
				path = selected;
				clearUpload();
			}
		} catch (cause) {
			error = cause instanceof Error ? cause.message : 'Could not open the file picker.';
		} finally {
			busy = false;
		}
	}

	async function search() {
		if (!job?.id) return;
		confirmingSearch = false;
		busy = true;
		error = '';
		candidates = undefined;
		try {
			candidates = await searchJobSources(job.id, sessionId, guidance);
		} catch (cause) {
			error = cause instanceof Error ? cause.message : 'Could not search for a source.';
		} finally {
			busy = false;
		}
	}
</script>

<dialog
	bind:this={dialog}
	aria-label="Restart background job"
	oncancel={(event) => {
		if (busy) event.preventDefault();
	}}
	class="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-lg overflow-y-auto rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/60"
>
	{#if job}
		<h2 class="font-medium">Restart {jobTitle(job)}</h2>
		<p class="mt-1 text-sm text-muted-foreground">
			Start a new attempt on {remote ? 'the server' : 'this laptop'}.
		</p>
		{#if missing}
			<div class="mt-4 space-y-3">
				<label class="block space-y-1 text-sm">
					<span>{remote ? 'File path on the server' : 'File path on this laptop'}</span>
					<Input
						bind:value={path}
						disabled={busy}
						oninput={() => {
							clearUpload();
							error = '';
						}}
					/>
				</label>
				{#if !remote}
					<Button size="sm" variant="outline" disabled={busy} onclick={() => void pick()}>
						Choose a local file
					</Button>
				{/if}
				<label class="block space-y-1 text-sm">
					<span>Or upload a file for this job</span>
					<Input
						bind:ref={uploadInput}
						type="file"
						disabled={busy}
						onchange={(event) => {
							upload = event.currentTarget.files?.[0];
							if (upload) {
								path = '';
								error = '';
							}
						}}
					/>
				</label>
				<label class="block space-y-1 text-sm">
					<span>Search guidance</span>
					<Input
						bind:value={guidance}
						maxlength={1000}
						placeholder="A filename or folder to look in"
						disabled={busy}
					/>
				</label>
				{#if confirmingSearch}
					<div class="space-y-2 rounded-md border p-3 text-sm">
						<p>
							The agent will search names and folders available to this lesson. You can choose a
							match before restarting.
						</p>
						<div class="flex flex-wrap gap-2">
							<Button size="sm" disabled={busy} onclick={() => void search()}>
								Confirm search
							</Button>
							<Button size="sm" variant="outline" onclick={() => (confirmingSearch = false)}>
								Cancel search
							</Button>
						</div>
					</div>
				{:else}
					<Button
						size="sm"
						variant="outline"
						disabled={busy}
						onclick={() => (confirmingSearch = true)}
					>
						Ask agent to search
					</Button>
				{/if}
				{#if candidates}
					{#if !candidates.length}<p role="status" class="text-sm">No matching files found.</p>{/if}
					{#each candidates as candidate (candidate)}
						<button
							type="button"
							aria-pressed={candidate === path}
							class="block w-full rounded-md border p-2 text-left text-sm wrap-anywhere aria-pressed:bg-accent"
							onclick={() => {
								path = candidate;
								clearUpload();
								error = '';
							}}
						>
							{candidate}
						</button>
					{/each}
				{/if}
			</div>
		{/if}
		{#if error}<p role="alert" class="mt-3 text-sm text-destructive">{error}</p>{/if}
		<div class="mt-4 flex justify-end gap-2">
			<Button variant="outline" disabled={busy} onclick={() => dialog?.close()}>Close</Button>
			<Button
				disabled={busy || (missing && !path.trim() && !upload)}
				onclick={() => void restart()}
			>
				{busy ? 'Working…' : 'Restart'}
			</Button>
		</div>
	{/if}
</dialog>
