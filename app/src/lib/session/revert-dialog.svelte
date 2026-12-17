<script lang="ts">
	import { onMount } from 'svelte';
	import { LoaderCircle } from '@lucide/svelte';
	import { ApiError, type RewindPreview } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { lossesOf } from './revert-losses.js';

	/** Confirms one permanent revert. If the history changed meanwhile, it shows the new losses and asks again. */
	let {
		unsent = [],
		preview: load,
		revert,
		onclose
	}: {
		/** The unsent drafts this revert deletes or replaces, one line each. */
		unsent?: string[];
		preview: () => Promise<RewindPreview>;
		/** `extract` asks to save the deleted teaching to the graph first, which calls a model. */
		revert: (version: string, requestId: string, extract: boolean) => Promise<RewindPreview | null>;
		/** `reverted` is false when the learner cancelled. */
		onclose: (reverted: boolean) => void;
	} = $props();
	const requestId = crypto.randomUUID();
	let preview = $state.raw<RewindPreview>();
	let changed = $state(false);
	let working = $state(false);
	/** The learner's consent to extract first; a changed preview withdraws it. */
	let extract = $state(false);
	const unextracted = $derived(preview?.unextracted_count ?? 0);
	const extracting = $derived(working && extract);
	let reverted = false;
	let error = $state<string>();

	const textOf = (cause: unknown) => (cause instanceof Error ? cause.message : String(cause));

	onMount(() => {
		load().then(
			(loaded) => (preview = loaded),
			(cause) => (error = textOf(cause))
		);
	});

	/** Shows what a failed extraction still lacks; new contents withdraw the consent to extract. */
	async function recount(confirmed: RewindPreview) {
		const next = await load().catch(() => confirmed);
		changed = next.version !== confirmed.version;
		if (changed || !next.unextracted_count) extract = false;
		preview = next;
	}

	async function confirm() {
		if (!preview || working) return;
		working = true;
		error = undefined;
		changed = false;
		try {
			const stale = await revert(preview.version, requestId, extract);
			if (!stale) {
				reverted = true;
				return onclose(true);
			}
			preview = stale;
			extract = false;
			changed = true;
		} catch (cause) {
			error = textOf(cause);
			if (cause instanceof ApiError && cause.code === 'extraction_failed') await recount(preview);
		} finally {
			working = false;
		}
	}
</script>

<Dialog.Root
	open
	onOpenChange={(open) => {
		if (!open && !working) onclose(false);
	}}
>
	<Dialog.Content
		class="gap-4 sm:max-w-sm"
		showCloseButton={false}
		data-testid="revert-dialog"
		onCloseAutoFocus={(event) => {
			if (reverted) event.preventDefault();
		}}
	>
		<Dialog.Header>
			<Dialog.Title>Revert to before this?</Dialog.Title>
			<Dialog.Description>
				Your input returns to the editor as a draft, replacing anything unsent there. Everything
				after it is deleted permanently.
			</Dialog.Description>
		</Dialog.Header>
		{#if changed}<p role="alert" class="text-sm text-destructive">
				The session changed, so nothing was deleted. Check the list again.
			</p>{/if}
		{#if preview}
			{@const losses = [...lossesOf(preview), ...unsent]}
			<div class="text-sm">
				<p class="font-medium">This deletes:</p>
				<ul data-testid="revert-losses" class="mt-1 list-disc pl-5 text-muted-foreground">
					{#each losses as loss (loss)}<li>{loss}</li>{:else}<li>This action</li>{/each}
				</ul>
			</div>
			{#if unextracted}
				<label class="flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5">
					<input
						type="checkbox"
						data-testid="revert-extract"
						class="mt-0.5 size-4 shrink-0 accent-primary"
						bind:checked={extract}
						disabled={working}
					/>
					<span class="min-w-0">
						<span class="block text-sm">Extract remaining knowledge before reverting</span>
						<span class="mt-1 block text-xs text-muted-foreground">
							{unextracted}
							{unextracted === 1 ? 'tutor reply is' : 'tutor replies are'} not in your knowledge graph
							yet. Extracting calls your models, which uses your plan, and can take a while.
						</span>
					</span>
				</label>
			{/if}
			{#if extracting}<p
					role="status"
					class="flex items-center gap-2 text-sm text-muted-foreground"
				>
					<LoaderCircle class="size-3.5 shrink-0 animate-spin" aria-hidden="true" />
					Extracting knowledge… Nothing is deleted until it finishes.
				</p>{/if}
			<p class="text-xs text-muted-foreground">
				Knowledge already in your graph stays, and so do files, notes, settings, and anything done
				outside this session.
			</p>
		{:else if !error}
			<p class="flex items-center gap-2 text-sm text-muted-foreground">
				<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" /> Checking what will be deleted…
			</p>
		{/if}
		{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
		<Dialog.Footer>
			<Button variant="outline" size="sm" disabled={working} onclick={() => onclose(false)}>
				Cancel
			</Button>
			<Button
				variant="destructive"
				size="sm"
				disabled={!preview || working}
				onclick={() => void confirm()}
			>
				{extracting ? 'Extracting…' : working ? 'Reverting…' : 'Revert'}
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
