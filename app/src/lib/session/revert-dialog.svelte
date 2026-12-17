<script lang="ts">
	import { onMount } from 'svelte';
	import { LoaderCircle } from '@lucide/svelte';
	import type { RewindPreview } from '#lib/api/client.js';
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
		revert: (version: string, requestId: string) => Promise<RewindPreview | null>;
		/** `reverted` is false when the learner cancelled. */
		onclose: (reverted: boolean) => void;
	} = $props();
	const requestId = crypto.randomUUID();
	let preview = $state.raw<RewindPreview>();
	let changed = $state(false);
	let working = $state(false);
	let reverted = false;
	let error = $state<string>();

	const textOf = (cause: unknown) => (cause instanceof Error ? cause.message : String(cause));

	onMount(() => {
		load().then(
			(loaded) => (preview = loaded),
			(cause) => (error = textOf(cause))
		);
	});

	async function confirm() {
		if (!preview || working) return;
		working = true;
		error = undefined;
		changed = false;
		try {
			const stale = await revert(preview.version, requestId);
			if (!stale) {
				reverted = true;
				return onclose(true);
			}
			preview = stale;
			changed = true;
		} catch (cause) {
			error = textOf(cause);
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
				{working ? 'Reverting…' : 'Revert'}
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
