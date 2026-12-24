<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Paperclip, Square } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import type { ComposerImages } from '#lib/session/composer-images.svelte.js';

	let {
		submitLabel,
		disabled,
		busy,
		compacting,
		onstop,
		models,
		actions,
		images,
		acceptsImages = true
	}: {
		submitLabel: string;
		disabled: boolean;
		busy: boolean;
		compacting: boolean;
		onstop: () => void;
		models?: Snippet;
		actions?: Snippet;
		/** The dock's attached images; without them the footer offers no Attach image button. */
		images?: ComposerImages;
		acceptsImages?: boolean;
	} = $props();
	let imageInput = $state<HTMLInputElement | null>(null);

	function pickImages() {
		if (acceptsImages) imageInput?.click();
		else images?.add([], false);
	}
</script>

<InputGroup.Addon align="block-end" class="flex-wrap">
	<span role="status" class="text-xs font-normal text-muted-foreground" class:sr-only={!compacting}>
		{compacting ? 'compacting session…' : ''}
	</span>
	{#if !compacting}
		<span aria-hidden="true" class="text-xs font-normal text-muted-foreground coarse:hidden">
			↵ submits · ⇧↵ newline
		</span>
	{/if}
	<div class="ml-auto flex max-w-full min-w-0 flex-wrap items-center justify-end gap-2">
		{#if images}
			<input
				bind:this={imageInput}
				type="file"
				accept="image/*"
				multiple
				hidden
				data-testid="dock-image-input"
				onchange={(event) => {
					images.add([...(event.currentTarget.files ?? [])], acceptsImages);
					event.currentTarget.value = '';
				}}
			/>
			<InputGroup.Button
				data-testid="dock-attach"
				aria-label="Attach image"
				title="Attach image"
				size="icon-sm"
				onclick={pickImages}
			>
				<Paperclip class="size-4" />
			</InputGroup.Button>
		{/if}
		{@render models?.()}
		{#if busy}<Button
				type="button"
				size="icon-sm"
				variant="ghost"
				class="text-destructive hover:text-destructive"
				aria-label="Stop"
				title="Stop response"
				onclick={onstop}
			>
				<Square class="size-4" />
			</Button>{/if}
		{@render actions?.()}
		<Button type="submit" size="sm" {disabled}>{submitLabel}</Button>
	</div>
</InputGroup.Addon>
