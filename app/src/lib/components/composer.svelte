<script lang="ts">
	import { onMount, type Snippet } from 'svelte';
	import { ArrowRight, ArrowUp, Square, X } from '@lucide/svelte';
	import type { FileReference } from '#lib/api/client.js';
	import { MAX_REFERENCES } from '#lib/files/file-selection.js';
	import FileIcon from '#lib/files/file-icon.svelte';
	import { previewKindFromPath } from '#lib/files/preview.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import { isPlainEnterOutsideFields } from '#lib/questions/keyboard.js';
	let {
		draft = $bindable(''),
		busy = false,
		compacting = false,
		disabled = false,
		placeholder = 'What do you want to learn?',
		queuedSteers = [],
		nextReady = false,
		references = [],
		onremovereference,
		focusToken = 0,
		onsend,
		onnext,
		onstop,
		models
	}: {
		draft?: string;
		busy?: boolean;
		compacting?: boolean;
		disabled?: boolean;
		placeholder?: string;
		queuedSteers?: { id: string; text: string }[];
		nextReady?: boolean;
		references?: FileReference[];
		onremovereference?: (index: number) => void;
		focusToken?: number;
		onsend: () => void;
		onnext?: () => void;
		onstop?: () => void;
		models?: Snippet;
	} = $props();
	const tooManyReferences = $derived(references.length > MAX_REFERENCES);
	const canSend = $derived(
		!disabled && !compacting && !tooManyReferences && draft.trim().length > 0
	);
	const offersNext = $derived(nextReady && !draft.trim());

	let textarea = $state<HTMLTextAreaElement | null>(null);
	$effect(() => {
		if (focusToken > 0) textarea?.focus({ preventScroll: true });
	});

	function windowEnter(event: KeyboardEvent) {
		if (!offersNext || !isPlainEnterOutsideFields(event)) return;
		event.preventDefault();
		onnext?.();
	}

	onMount(() => {
		window.addEventListener('keydown', windowEnter);
		return () => window.removeEventListener('keydown', windowEnter);
	});
</script>

<div
	class="mx-auto w-full max-w-3xl shrink-0 p-6 max-md:p-3 max-md:pb-[calc(0.75rem+var(--safe-bottom))]"
>
	{#if queuedSteers.length}<div
			data-testid="queued-steers"
			class="flex flex-col items-end gap-0.5 pr-4 pb-1"
		>
			{#each queuedSteers as steer (steer.id)}<span
					title={steer.text}
					class="block max-w-60 truncate text-xs text-muted-foreground/70"
				>
					{steer.text}
				</span>{/each}
		</div>{/if}
	<InputGroup.Root class="rounded-xl bg-card p-2 shadow-sm">
		{#if references.length}
			<ul
				data-testid="composer-references"
				aria-label="Quoted passages"
				class="flex w-full flex-wrap gap-1.5 px-1 pt-1"
			>
				{#each references as reference, index (index)}
					<li
						title={reference.path}
						class="flex max-w-full min-w-0 items-start gap-1.5 rounded-md border bg-muted/40 py-1 pr-1 pl-2 text-xs"
					>
						<FileIcon kind={previewKindFromPath(reference.path)} />
						<span class="flex min-w-0 flex-col">
							<span class="truncate font-medium">
								{reference.name}{#if reference.page}<span class="text-muted-foreground">
										· p. {reference.page}
									</span>{/if}
							</span>
							{#if reference.quote}<span class="line-clamp-1 text-muted-foreground">
									{reference.quote}
								</span>{/if}
						</span>
						<button
							type="button"
							aria-label="Remove reference {reference.name}"
							class="rounded-sm p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
							onclick={() => onremovereference?.(index)}
						>
							<X class="size-3" aria-hidden="true" />
						</button>
					</li>
				{/each}
			</ul>
		{/if}
		{#if tooManyReferences}
			<p role="alert" class="px-2 text-xs text-destructive" data-testid="composer-references-limit">
				At most {MAX_REFERENCES} quotes per message — remove {references.length - MAX_REFERENCES} to send.
			</p>
		{/if}
		<InputGroup.Textarea
			bind:ref={textarea}
			bind:value={draft}
			aria-label="What do you want to learn?"
			{placeholder}
			class="min-h-20 resize-none"
			onkeydown={(event) => {
				if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
					event.preventDefault();
					if (canSend) onsend();
					else if (offersNext) onnext?.();
					else if (busy && !draft.trim()) onstop?.();
				}
			}}
		/>
		<InputGroup.Addon align="block-end" class="justify-end">
			{@render models?.()}
			{#if busy && !draft.trim()}<InputGroup.Button
					aria-label="Stop"
					size="icon-sm"
					onclick={onstop}
				>
					<Square class="size-4" />
				</InputGroup.Button>
			{:else if offersNext}<InputGroup.Button
					data-testid="next-problem"
					variant="default"
					size="sm"
					class="bg-green-600 text-white hover:bg-green-600/90"
					onclick={onnext}
				>
					Next problem <ArrowRight class="size-4" />
				</InputGroup.Button>
			{:else}<InputGroup.Button
					aria-label="Send"
					variant="default"
					size="icon-sm"
					disabled={!canSend}
					onclick={onsend}
				>
					<ArrowUp class="size-4" />
				</InputGroup.Button>{/if}
		</InputGroup.Addon>
	</InputGroup.Root>
</div>
