<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import { onDestroy, onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { Folder, X } from '@lucide/svelte';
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
	import {
		OPENING_FAILURE,
		modelsReady,
		needsModelSetup,
		stashOpening
	} from '#lib/session/opening.js';
	import { creatableKinds, newSessionQuery, type NewSessionMode } from './new-session-query.js';
	import Composer from './composer.svelte';
	import ModelControls from './model-controls.svelte';
	import SetupDialog from './setup-dialog.svelte';
	import { acceptsImages as modelAcceptsImages, pickServes } from '#lib/models/picks.js';
	import { ComposerImages } from '#lib/session/composer-images.svelte.js';
	import {
		NEW_SESSION_DRAFT_KEY,
		composerDraftSignature,
		deleteComposerDraft,
		readComposerDraft,
		saveComposerDraft,
		sessionDraftKey
	} from '#lib/session/composer-drafts.js';
	import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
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
	const initialDraft = readComposerDraft(NEW_SESSION_DRAFT_KEY);
	let pick = $state<ModelPick | null>(null);
	let setup = $state(false);
	let menu = $state(false);
	let notice = $state<string | null>(null);
	let draft = $state(initialDraft?.text ?? '');
	let picking = $state(false);
	let busy = $state(false);
	let error = $state<string | null>(null);
	let recentFolders = $state<string[]>([]);
	let attachedPaths = $state<string[]>([]);
	const images = new ComposerImages();
	if (initialDraft?.images.length) images.addRestored(initialDraft.images);
	const effectivePick = $derived(pickServes(modelCatalog.catalog, pick, kind) ? pick : null);
	const acceptsImages = $derived(modelAcceptsImages(modelCatalog.catalog, effectivePick));
	let disposed = false;
	let clearingOnNavigate = false;
	let lastSavedDraft = composerDraftSignature(
		initialDraft ?? { text: '', references: [], images: [] }
	);
	function persistDraft() {
		const current = { text: draft, references: [], images: [...images.uploaded] };
		if (disposed || clearingOnNavigate) return;
		const signature = composerDraftSignature(current);
		if (signature === lastSavedDraft) return;
		saveComposerDraft(NEW_SESSION_DRAFT_KEY, current);
		lastSavedDraft = signature;
	}
	$effect(() => {
		persistDraft();
	});
	onMount(() => {
		window.addEventListener('pagehide', persistDraft);
		return () => window.removeEventListener('pagehide', persistDraft);
	});
	onDestroy(() => {
		if (clearingOnNavigate) deleteComposerDraft(NEW_SESSION_DRAFT_KEY);
		else persistDraft();
		disposed = true;
		images.clear();
	});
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
		return () => abort.abort(ABORTED);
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
			sessionKindFilter.created('code');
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
		if (kind === 'code' || !hasMessage || images.blocked || busy) return;
		if (!acceptsImages && images.items.length > 0) return;
		busy = true;
		error = null;
		try {
			if (!(await modelsReady())) {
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
				sessionKindFilter.created(kind);
			}
			stashOpening(created.id, text, false, null, snapshotImages);
			saveComposerDraft(sessionDraftKey(created.id), {
				text,
				references: [],
				images: snapshotImages
			});
			if (kind !== 'chat') picks.clear();
			clearingOnNavigate = true;
			await goto(resolve('/(lesson)/session/[id]', { id: created.id }));
			draft = '';
			images.clear();
			deleteComposerDraft(NEW_SESSION_DRAFT_KEY);
			lastSavedDraft = '';
		} catch (cause) {
			clearingOnNavigate = false;
			if (needsModelSetup(cause)) setup = true;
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

<section
	class="relative flex h-full min-w-0 flex-col justify-center-safe overflow-y-auto py-6"
	aria-label="Lesson"
>
	<div class="mx-auto flex w-full max-w-3xl shrink-0 flex-col items-start px-6 max-md:px-3">
		<h1 class="text-2xl font-semibold tracking-tight">New session</h1>
		<div
			role="group"
			aria-label="Session kind"
			data-testid="session-kind-toggle"
			class="mt-5 flex max-w-full flex-wrap gap-1 rounded-xl bg-muted p-1"
		>
			{#each creatableKinds(!desktopClient) as choice (choice.mode)}
				{@const active = kind === choice.mode}
				<Button
					href={sessionPath(choice.mode)}
					onclick={() => changeMode(choice.mode)}
					variant="ghost"
					size="sm"
					data-sveltekit-replacestate
					aria-current={active ? 'page' : undefined}
					data-testid={`kind-${choice.mode}`}
					class={cn(
						'gap-2 px-3 max-md:px-2',
						active
							? 'bg-background text-foreground shadow-sm hover:bg-background'
							: 'text-muted-foreground'
					)}
				>
					<choice.icon class="size-4 max-sm:hidden" aria-hidden="true" />
					{choice.mode === 'teach' ? 'Teach' : choice.label}
				</Button>
			{/each}
		</div>
		<p class="mt-4 mb-2 text-sm leading-6 text-muted-foreground">
			{kind === 'practice'
				? 'Work through problems one at a time, with hints when you need them.'
				: kind === 'chat'
					? 'Ask anything, explore how Verstehen works, or prepare a lesson or practice session.'
					: kind === 'code'
						? 'Pick a project folder to open terminals and coding agents.'
						: 'Start with a topic. Your tutor will ask what you already know, then build a lesson.'}
		</p>
		{#if kind === 'code'}
			<div class="mt-3 flex w-full flex-col items-start gap-5">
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
			<div class="mx-auto w-full max-w-3xl px-6 max-md:px-3">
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
				class="mx-auto flex w-full max-w-3xl flex-wrap items-center gap-1.5 px-6 pb-1 max-md:px-3"
				data-testid="new-session-attachments"
			>
				{#each attachedPaths as path (path)}
					<span
						class="flex min-w-0 items-center gap-1 rounded-md border bg-card py-0.5 pr-1 pl-2.5 text-xs"
						title={path}
						data-testid="attached-chip"
					>
						<span class="truncate">{fileName(path)}</span>
						<button
							type="button"
							class="grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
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
