<script lang="ts">
	import MessageCopyButton from '#lib/components/message-copy-button.svelte';
	import * as Bubble from '#lib/components/ui/bubble/index.js';
	import * as Message from '#lib/components/ui/message/index.js';
	import type { FileReference, UserImage } from '#lib/api/client.js';
	import FileIcon from '#lib/files/file-icon.svelte';
	import { previewKindFromPath } from '#lib/files/preview.js';
	import { formatMessageTime } from '#lib/session/message-meta.js';
	import MessageImages from '#lib/session/message-images.svelte';

	let {
		content,
		createdAt,
		references = [],
		images = [],
		onopenreference
	}: {
		content: string;
		createdAt?: string;
		references?: FileReference[];
		images?: UserImage[];
		onopenreference?: (reference: FileReference) => void;
	} = $props();
	const time = $derived(formatMessageTime(createdAt));
	const imageOnly = $derived(!content.trim() && images.length > 0);
</script>

{#snippet citation(reference: FileReference)}
	<FileIcon kind={previewKindFromPath(reference.path)} />
	<span class="flex min-w-0 flex-col text-left">
		<span class="truncate font-medium">
			{reference.name}{#if reference.page}<span
					class="ml-1.5 rounded-sm bg-muted px-1 text-muted-foreground"
				>
					p. {reference.page}
				</span>{/if}
		</span>
		{#if reference.quote}<span class="line-clamp-2 text-muted-foreground">
				{reference.quote}
			</span>{/if}
	</span>
{/snippet}

<Message.Root align="end">
	<div class="flex w-full min-w-0 flex-col items-end gap-1">
		<MessageImages {images} />
		{#each references as reference, index (index)}
			{@const cardClass =
				'flex max-w-full min-w-0 items-start gap-1.5 rounded-lg border bg-card px-2.5 py-1.5 text-xs'}
			{#if onopenreference}
				<button
					type="button"
					data-testid="message-reference"
					title="Open {reference.name}{reference.page ? ` (p. ${reference.page})` : ''}"
					class="{cardClass} transition-colors hover:bg-accent"
					onclick={() => onopenreference(reference)}
				>
					{@render citation(reference)}
				</button>
			{:else}
				<div data-testid="message-reference" title={reference.path} class={cardClass}>
					{@render citation(reference)}
				</div>
			{/if}
		{/each}
		{#if !imageOnly}
			<Message.Content>
				<Bubble.Root variant="muted" align="end">
					<Bubble.Content class="whitespace-pre-wrap">{content}</Bubble.Content>
				</Bubble.Root>
			</Message.Content>
		{/if}
		<div
			data-testid="user-message-footer"
			class="flex items-center justify-end gap-1.5 text-xs text-muted-foreground opacity-0 transition-opacity group-focus-within/message:opacity-100 group-hover/message:opacity-100 coarse:opacity-100"
		>
			{#if time}
				<time
					data-testid="user-message-time"
					datetime={createdAt}
					title={time.full}
					class="px-1 text-muted-foreground/70 tabular-nums"
				>
					{time.short}
				</time>
			{/if}
			{#if !imageOnly}<MessageCopyButton text={content} label="Copy your message" />{/if}
		</div>
	</div>
</Message.Root>
