<script lang="ts">
	import { untrack } from 'svelte';
	import { LoaderCircle } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Textarea } from '#lib/components/ui/textarea/index.js';

	/** Mirrors the backend's limit on one folder's instructions. */
	const MAX_INSTRUCTIONS = 10_000;

	let {
		folder,
		onsave,
		onclose
	}: {
		folder: { name: string; instructions?: string | null };
		/** Saves the text; an empty one clears the folder's instructions. */
		onsave: (instructions: string) => Promise<unknown>;
		onclose: () => void;
	} = $props();

	let text = $state(untrack(() => folder.instructions ?? ''));
	let saving = $state(false);
	let error = $state<string>();
	const unchanged = $derived(text === (folder.instructions ?? ''));

	async function save() {
		saving = true;
		error = undefined;
		try {
			await onsave(text);
			onclose();
		} catch (cause) {
			error = cause instanceof Error ? cause.message : String(cause);
		} finally {
			saving = false;
		}
	}
</script>

<Dialog.Root open onOpenChange={(open) => !open && !saving && onclose()}>
	<Dialog.Content
		class="sm:max-w-lg"
		aria-label="Instructions for {folder.name}"
		data-testid="folder-instructions-dialog"
	>
		<Dialog.Header>
			<Dialog.Title class="truncate text-sm">{folder.name}</Dialog.Title>
			<Dialog.Description>
				Teaching, Practice, and Chat sessions in this folder and its subfolders follow these from
				their next turn. A subfolder's instructions take precedence.
			</Dialog.Description>
		</Dialog.Header>
		<Textarea
			bind:value={text}
			maxlength={MAX_INSTRUCTIONS}
			placeholder="For example: use SI units, and give examples from physics."
			aria-label="Instructions"
			class="max-h-80 min-h-32 font-mono text-xs"
			data-testid="folder-instructions-text"
		/>
		<p class="text-right text-xs text-muted-foreground tabular-nums">
			Markdown · {text.length.toLocaleString()} / {MAX_INSTRUCTIONS.toLocaleString()}
		</p>
		{#if error}
			<p role="alert" class="rounded-sm bg-destructive/10 px-3 py-1.5 text-xs text-destructive">
				{error}
			</p>
		{/if}
		<Dialog.Footer>
			<Button variant="outline" size="sm" disabled={saving} onclick={onclose}>Cancel</Button>
			<Button
				size="sm"
				disabled={saving || unchanged}
				data-testid="folder-instructions-save"
				onclick={() => void save()}
			>
				{#if saving}<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />{/if}
				Save
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
