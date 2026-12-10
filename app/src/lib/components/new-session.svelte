<script lang="ts">
	import { onDestroy } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { Dumbbell, Folder, MessageSquare, Terminal, X } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { cn } from '#lib/utils.js';
	import {
		ApiError,
		type ModelPick,
		createCodeSession,
		createSession,
		listRecentCodeFolders,
		pickCodeFolder,
		pickSessionFiles,
		pickSessionFolder
	} from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import { models as modelCatalog } from '#lib/models/catalog.svelte.js';
	import ChainTable from '#lib/graph/chain-table.svelte';
	import NodePicker from '#lib/graph/node-picker.svelte';
	import { picks } from '#lib/graph/picks.svelte.js';
	import { fileName } from '#lib/files/preview.js';
	import { OPENING_FAILURE, stashOpening } from '#lib/session/opening.js';
	import { newSessionQuery, type NewSessionMode } from './new-session-query.js';
	import Composer from './composer.svelte';
	import ModelControls from './model-controls.svelte';
	import SetupDialog from './setup-dialog.svelte';
	import {
		acceptsImages as modelAcceptsImages,
		pickServes,
		slotsComplete
	} from '#lib/models/picks.js';
	import { ComposerImages } from '#lib/session/composer-images.svelte.js';
	const toggleClass = (active: boolean) =>
		cn(
			'rounded-sm px-3',
			active ? 'bg-accent text-foreground' : 'text-muted-foreground hover:text-foreground'
		);
	const desktopClient = clientMode() !== 'remote';
	const modeParam = $derived(page.url.searchParams.get('mode'));
	const kind = $derived<NewSessionMode>(
		modeParam === 'practice'
			? 'practice'
			: modeParam === 'chat'
				? 'chat'
				: modeParam === 'code' && desktopClient
					? 'code'
					: 'teach'
	);
	const folderId = $derived(page.url.searchParams.get('folder') ?? undefined);
	const sessionPath = (mode: NewSessionMode) =>
		`${resolve('/(lesson)/session/new')}${newSessionQuery(mode, folderId)}`;
	function changeMode(mode: NewSessionMode) {
		if (!pickServes(modelCatalog.catalog, pick, mode)) pick = null;
	}
	let pick = $state<ModelPick | null>(null);
	let setup = $state(false);
	let menu = $state(false);
	let notice = $state<string | null>(null);
	let draft = $state('');
	let picking = $state(false);
	let busy = $state(false);
	let error = $state<string | null>(null);
	let recentFolders = $state<string[]>([]);
	let attachedPaths = $state<string[]>([]);
	const images = new ComposerImages();
	const effectivePick = $derived(pickServes(modelCatalog.catalog, pick, kind) ? pick : null);
	const acceptsImages = $derived(modelAcceptsImages(modelCatalog.catalog, effectivePick));
	onDestroy(() => images.clear());
	let created:
		| { text: string; id: string; kind: Exclude<NewSessionMode, 'code'>; folderId?: string }
		| undefined;

	async function attach(pick: () => Promise<string[]>) {
		if (busy) return;
		error = null;
		try {
			const chosen = await pick();
			attachedPaths = [...new Set([...attachedPaths, ...chosen])];
			created = undefined;
		} catch (cause) {
			error = cause instanceof Error ? cause.message : 'Could not open the file picker.';
		}
	}

	async function chooseFolder(): Promise<string[]> {
		const chosen = await pickSessionFolder();
		return chosen ? [chosen] : [];
	}

	function detach(path: string) {
		if (busy) return;
		attachedPaths = attachedPaths.filter((candidate) => candidate !== path);
		created = undefined;
	}

	$effect(() => {
		if (kind !== 'code') return;
		const abort = new AbortController();
		listRecentCodeFolders(abort.signal)
			.then((folders) => {
				if (!abort.signal.aborted) recentFolders = folders;
			})
			.catch(() => {
				if (!abort.signal.aborted) recentFolders = [];
			});
		return () => abort.abort();
	});

	function folderName(path: string): string {
		const normalized = path.replace(/\/+$/, '');
		const last = normalized.split('/').pop();
		return last || path;
	}

	async function openCodeFolder(folder: string) {
		if (busy) return;
		busy = true;
		error = null;
		try {
			const createdCode = await createCodeSession(folder, folderId);
			await goto(resolve('/(lesson)/session/[id]', { id: createdCode.id }));
		} catch (cause) {
			if (cause instanceof ApiError && cause.status === 400 && folderId) {
				error = `${cause.message} Pick a folder again to start at the top level.`;
				// eslint-disable-next-line svelte/no-navigation-without-resolve
				await goto(resolve('/(lesson)/session/new') + newSessionQuery('code'), {
					replaceState: true
				});
			} else {
				error =
					cause instanceof Error
						? cause.message
						: 'Could not start a Code session for that folder.';
			}
		} finally {
			busy = false;
		}
	}

	async function pickFolder() {
		if (busy) return;
		busy = true;
		error = null;
		try {
			const chosen = await pickCodeFolder();
			busy = false;
			if (chosen) await openCodeFolder(chosen);
		} catch (cause) {
			error = cause instanceof Error ? cause.message : 'Could not open folder picker.';
			busy = false;
		}
	}

	async function start() {
		const text = draft;
		const snapshotImages = [...images.uploaded];
		const snapshotPaths = [...attachedPaths];
		const hasMessage = text.trim() !== '' || images.items.length > 0;
		if (kind === 'code' || !hasMessage || images.uploading || images.failed || busy) return;
		if (!acceptsImages && images.items.length > 0) return;
		busy = true;
		error = null;
		try {
			const catalog = await modelCatalog.load();
			if (!catalog) throw new Error(modelCatalog.error ?? 'Models could not be loaded.');
			if (!slotsComplete(catalog.slots)) {
				setup = true;
				return;
			}
			if (created?.text !== text || created.kind !== kind || created.folderId !== folderId) {
				const graphContext =
					kind !== 'chat' && picks.items.length ? { propositions: picks.items } : undefined;
				created = {
					text,
					kind,
					folderId,
					...(await createSession(
						text.trim(),
						effectivePick,
						graphContext,
						kind,
						folderId,
						undefined,
						snapshotPaths
					))
				};
			}
			stashOpening(created.id, text, false, null, snapshotImages);
			if (kind !== 'chat') picks.clear();
			await goto(resolve('/(lesson)/session/[id]', { id: created.id }));
		} catch (cause) {
			if (cause instanceof ApiError && cause.code === 'models_not_configured') setup = true;
			else if (cause instanceof ApiError && cause.code === 'model_unavailable') {
				notice = cause.reason ?? cause.message;
				menu = true;
			} else if (cause instanceof ApiError && cause.status === 400 && folderId) {
				error = `${cause.message} Your next message starts the session at the top level.`;
				created = undefined;
				// eslint-disable-next-line svelte/no-navigation-without-resolve
				await goto(resolve('/(lesson)/session/new') + newSessionQuery(kind), {
					replaceState: true
				});
			} else error = OPENING_FAILURE;
		} finally {
			busy = false;
		}
	}
</script>

<section class="relative flex h-full min-w-0 flex-col" aria-label="Lesson">
	<div
		class="flex min-h-0 flex-1 flex-col items-center justify-center-safe overflow-y-auto px-6 pb-10 text-center max-md:px-4 max-md:pb-4"
	>
		<h1 class="text-2xl font-semibold tracking-tight">New session</h1>
		<p class="mt-3 max-w-lg text-sm leading-6 text-muted-foreground">
			{kind === 'practice'
				? 'The practitioner will pose problems on what you want to practice.'
				: kind === 'chat'
					? 'Ask anything, explore how Verstehen works, or prepare a lesson or practice session.'
					: kind === 'code'
						? 'Pick a project folder to open terminals and coding agents.'
						: 'The teacher will open by probing what you already know.'}
		</p>
		<div
			role="group"
			aria-label="Session kind"
			data-testid="session-kind-toggle"
			class="mt-5 flex items-center gap-0.5 rounded-md border bg-background p-0.5"
		>
			<Button
				href={sessionPath('teach')}
				onclick={() => changeMode('teach')}
				variant="ghost"
				size="xs"
				data-sveltekit-replacestate
				aria-current={kind === 'teach' ? 'page' : undefined}
				data-testid="kind-teach"
				class={toggleClass(kind === 'teach')}
			>
				Teach
			</Button>
			<Button
				href={sessionPath('practice')}
				onclick={() => changeMode('practice')}
				variant="ghost"
				size="xs"
				data-sveltekit-replacestate
				aria-current={kind === 'practice' ? 'page' : undefined}
				data-testid="kind-practice"
				class={toggleClass(kind === 'practice')}
			>
				<Dumbbell class="size-3" aria-hidden="true" /> Practice
			</Button>
			<Button
				href={sessionPath('chat')}
				onclick={() => changeMode('chat')}
				variant="ghost"
				size="xs"
				data-sveltekit-replacestate
				aria-current={kind === 'chat' ? 'page' : undefined}
				data-testid="kind-chat"
				class={toggleClass(kind === 'chat')}
			>
				<MessageSquare class="size-3" aria-hidden="true" /> Chat
			</Button>
			{#if desktopClient}
				<Button
					href={sessionPath('code')}
					onclick={() => changeMode('code')}
					variant="ghost"
					size="xs"
					data-sveltekit-replacestate
					aria-current={kind === 'code' ? 'page' : undefined}
					data-testid="kind-code"
					class={toggleClass(kind === 'code')}
				>
					<Terminal class="size-3" aria-hidden="true" /> Code
				</Button>
			{/if}
		</div>
		{#if kind === 'code'}
			<div class="mt-6 flex w-full max-w-md flex-col items-center gap-5">
				<Button
					type="button"
					data-testid="choose-code-folder"
					disabled={busy}
					onclick={() => void pickFolder()}
					class="gap-2"
				>
					<Folder class="size-4" aria-hidden="true" /> Choose folder…
				</Button>
				{#if error}
					<p role="alert" class="text-sm text-destructive">{error}</p>
				{/if}
				<div class="w-full text-left" data-testid="recent-code-folders">
					<p class="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
						Recent project folders
					</p>
					{#if recentFolders.length > 0}
						<div class="flex flex-col gap-1 rounded-lg border bg-card/50 p-1">
							{#each recentFolders as folder (folder)}
								<button
									type="button"
									disabled={busy}
									class="flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm transition-colors hover:bg-accent disabled:opacity-50"
									onclick={() => void openCodeFolder(folder)}
								>
									<Folder class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
									<span class="min-w-0 flex-1">
										<span class="block truncate font-medium">{folderName(folder)}</span>
										<span class="block truncate font-mono text-xs text-muted-foreground">
											{folder}
										</span>
									</span>
								</button>
							{/each}
						</div>
					{:else}
						<p
							class="rounded-lg border border-dashed px-3 py-4 text-center text-xs text-muted-foreground"
						>
							No recent project folders yet.
						</p>
					{/if}
				</div>
			</div>
		{/if}
	</div>
	{#if kind !== 'code'}
		{#if error}<p role="alert" class="mx-auto max-w-3xl px-6 text-sm text-destructive max-md:px-4">
				{error}
			</p>{/if}
		{#if kind !== 'chat'}
			<div class="mx-auto w-full max-w-3xl px-6 max-md:px-4">
				<NodePicker
					count={picks.items.length}
					onopen={() => (picking = true)}
					onclear={() => {
						picks.clear();
						created = undefined;
					}}
				/>
			</div>
		{/if}
		{#if desktopClient && attachedPaths.length}
			<div
				class="mx-auto flex w-full max-w-3xl flex-wrap items-center gap-1.5 px-6 pb-1 max-md:px-4"
				data-testid="new-session-attachments"
			>
				{#each attachedPaths as path (path)}
					<span
						class="flex items-center gap-1 rounded-full border bg-card py-0.5 pr-1 pl-2.5 text-xs"
						title={path}
						data-testid="attached-chip"
					>
						{fileName(path)}
						<button
							type="button"
							class="rounded-full p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
							aria-label="Remove {fileName(path)}"
							disabled={busy}
							onclick={() => detach(path)}
						>
							<X class="size-3" aria-hidden="true" />
						</button>
					</span>
				{/each}
			</div>
		{/if}
		<Composer
			bind:draft
			{images}
			{acceptsImages}
			disabled={busy}
			onattachfile={desktopClient ? () => void attach(pickSessionFiles) : undefined}
			onattachfolder={desktopClient ? () => void attach(chooseFolder) : undefined}
			placeholder={kind === 'practice'
				? 'What do you want to practice?'
				: kind === 'chat'
					? 'Ask about Verstehen, your notes, or anything else…'
					: 'What do you want to learn?'}
			onsend={() => void start()}
		>
			{#snippet models()}<ModelControls
					pick={effectivePick}
					{kind}
					onpick={(value) => {
						pick = value;
						created = undefined;
					}}
					bind:open={menu}
					{notice}
				/>{/snippet}
		</Composer>
		{#if picking}<ChainTable
				mode="pick"
				onclose={() => {
					picking = false;
					created = undefined;
				}}
			/>{/if}
		{#if setup}<SetupDialog onclose={() => (setup = false)} ondone={() => (setup = false)} />{/if}
	{/if}
</section>
