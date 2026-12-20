<script lang="ts">
	import { onMount, type Snippet } from 'svelte';
	import { Popover } from 'bits-ui';
	import {
		ArrowRight,
		ArrowUp,
		FilePlus,
		FolderPlus,
		ImagePlus,
		Paperclip,
		Square
	} from '@lucide/svelte';
	import type { Reference } from '#lib/api/client.js';
	import { clientMode } from '#lib/api/connection.js';
	import { MAX_REFERENCES } from '#lib/references/reference.js';
	import RevertButton from '#lib/session/revert-button.svelte';
	import ReferenceChips from '#lib/references/reference-chips.svelte';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import { isPlainEnterOutsideFields } from '#lib/questions/keyboard.js';
	import {
		ComposerImages,
		dragOverFiles,
		dropFiles,
		pasteImages
	} from '#lib/session/composer-images.svelte.js';
	import PendingImages from '#lib/session/pending-images.svelte';
	import MarkdownInput from './markdown-input.svelte';
	let {
		draft = $bindable(''),
		busy = false,
		compacting = false,
		disabled = false,
		placeholder = 'What do you want to learn?',
		queuedSteers = [],
		onrevertsteer,
		nextReady = false,
		references = [],
		onremovereference,
		images = new ComposerImages(),
		acceptsImages = true,
		onattachfile,
		onattachfolder,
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
		onrevertsteer?: (id: string) => void;
		nextReady?: boolean;
		references?: Reference[];
		onremovereference?: (index: number) => void;
		images?: ComposerImages;
		acceptsImages?: boolean;
		onattachfile?: () => void;
		onattachfolder?: () => void;
		focusToken?: number;
		onsend: () => void;
		onnext?: () => void;
		onstop?: () => void;
		models?: Snippet;
	} = $props();
	const tooManyReferences = $derived(references.length > MAX_REFERENCES);
	const empty = $derived(!draft.trim() && images.items.length === 0);
	const imagesBlockSending = $derived(
		images.blocked || (!acceptsImages && images.items.length > 0)
	);
	const canSend = $derived(
		!disabled && !compacting && !tooManyReferences && !imagesBlockSending && !empty
	);
	const offersNext = $derived(nextReady && empty);
	const attachMenu = $derived(clientMode() !== 'remote' && (!!onattachfile || !!onattachfolder));

	let input = $state<MarkdownInput | null>(null);
	let imageInput = $state<HTMLInputElement | null>(null);
	let attachMenuOpen = $state(false);

	function pickImages() {
		if (disabled) return;
		if (acceptsImages) imageInput?.click();
		else images.add([], false);
	}

	const attach = (files: File[]) => {
		if (!disabled) images.add(files, acceptsImages);
	};
	$effect(() => {
		if (disabled) attachMenuOpen = false;
	});
	$effect(() => {
		if (focusToken > 0) input?.focus({ preventScroll: true });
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

{#snippet attachItem(testid: string, label: string, Icon: typeof ImagePlus, run: () => void)}
	<button
		type="button"
		data-testid={testid}
		class="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs hover:bg-accent"
		onclick={() => {
			attachMenuOpen = false;
			if (!disabled) run();
		}}
	>
		<Icon class="size-3.5 text-muted-foreground" aria-hidden="true" />
		{label}
	</button>
{/snippet}

<div
	class="mx-auto w-full max-w-3xl shrink-0 px-6 pt-2 pb-5 max-md:px-3 max-md:pb-[calc(0.75rem+var(--safe-bottom))]"
>
	{#if queuedSteers.length}<div
			data-testid="queued-steers"
			class="flex flex-col items-end gap-0.5 pr-4 pb-1"
		>
			{#each queuedSteers as steer (steer.id)}<div
					class="group/revert pointer-events-auto flex items-center gap-1 rounded-md bg-background/85 px-2 py-0.5 backdrop-blur-sm outline-none"
					tabindex="-1"
				>
					{#if onrevertsteer}<RevertButton
							action="this queued message"
							onrevert={() => onrevertsteer(steer.id)}
						/>{/if}
					<span title={steer.text} class="block max-w-60 truncate text-xs text-muted-foreground/70">
						{steer.text}
					</span>
				</div>{/each}
		</div>{/if}
	<InputGroup.Root
		class="pointer-events-auto rounded-xl border-border bg-card p-2 shadow-md has-[[data-slot=input-group-control]:focus-visible]:border-foreground/20 has-[[data-slot=input-group-control]:focus-visible]:ring-0"
		onpaste={(event) => pasteImages(event, attach, (message) => (images.notice = message))}
		ondragover={dragOverFiles}
		ondrop={(event) => {
			if (disabled) event.preventDefault();
			else dropFiles(event, attach);
		}}
	>
		<ReferenceChips
			{references}
			testid="composer-references"
			onremove={(index) => onremovereference?.(index)}
		/>
		{#if tooManyReferences}
			<p role="alert" class="px-2 text-xs text-destructive" data-testid="composer-references-limit">
				At most {MAX_REFERENCES} quotes per message — remove {references.length - MAX_REFERENCES} to send.
			</p>
		{/if}
		<PendingImages {images} {acceptsImages} {disabled} />
		<MarkdownInput
			bind:this={input}
			bind:value={draft}
			aria-label="What do you want to learn?"
			{placeholder}
			class="max-h-60 min-h-14"
			onkeydown={(event) => {
				if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
					event.preventDefault();
					if (canSend) onsend();
					else if (offersNext) onnext?.();
					else if (busy && empty) onstop?.();
				}
			}}
		/>
		<InputGroup.Addon align="block-end" class="justify-end">
			<input
				bind:this={imageInput}
				type="file"
				accept="image/*"
				multiple
				hidden
				data-testid="composer-image-input"
				{disabled}
				onchange={(event) => {
					attach([...(event.currentTarget.files ?? [])]);
					event.currentTarget.value = '';
				}}
			/>
			{#if attachMenu}
				<Popover.Root bind:open={attachMenuOpen}>
					<Popover.Trigger>
						{#snippet child({ props })}<InputGroup.Button
								{...props}
								data-testid="composer-attach"
								aria-label="Attach"
								size="icon-sm"
								{disabled}
							>
								<Paperclip class="size-4" />
							</InputGroup.Button>{/snippet}
					</Popover.Trigger>
					<Popover.Portal>
						<Popover.Content
							side="top"
							align="start"
							sideOffset={8}
							aria-label="Attach"
							class="z-50 min-w-40 rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg outline-none"
						>
							{@render attachItem('composer-attach-image', 'Attach image…', ImagePlus, pickImages)}
							{#if onattachfile}
								{@render attachItem('composer-attach-file', 'Attach file…', FilePlus, onattachfile)}
							{/if}
							{#if onattachfolder}
								{@render attachItem(
									'composer-attach-folder',
									'Attach folder…',
									FolderPlus,
									onattachfolder
								)}
							{/if}
						</Popover.Content>
					</Popover.Portal>
				</Popover.Root>
			{:else}
				<InputGroup.Button
					data-testid="composer-attach"
					aria-label="Attach image"
					size="icon-sm"
					{disabled}
					onclick={pickImages}
				>
					<Paperclip class="size-4" />
				</InputGroup.Button>
			{/if}
			{@render models?.()}
			{#if busy && empty}<InputGroup.Button
					aria-label="Stop"
					size="icon-sm"
					class="text-destructive hover:text-destructive"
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
