<script lang="ts">
	import MessageCopyButton from '#lib/components/message-copy-button.svelte';
	import * as Bubble from '#lib/components/ui/bubble/index.js';
	import * as Message from '#lib/components/ui/message/index.js';
	import type { Reference, UserImage } from '#lib/api/client.js';
	import ReferenceCard from '#lib/references/reference-card.svelte';
	import { formatMessageTime } from '#lib/session/message-meta.js';
	import RevertButton from '#lib/session/revert-button.svelte';
	import MessageImages from '#lib/session/message-images.svelte';
	import LearnerMarkdown from './learner-markdown.svelte';

	let {
		content,
		createdAt,
		references = [],
		images = [],
		onrevert
	}: {
		content: string;
		createdAt?: string;
		references?: Reference[];
		images?: UserImage[];
		onrevert?: () => void;
	} = $props();
	const time = $derived(formatMessageTime(createdAt));
	const imageOnly = $derived(!content.trim() && images.length > 0);
</script>

<Message.Root align="end" class="group/revert outline-none" tabindex={-1}>
	<div class="flex w-full min-w-0 flex-col items-end gap-1">
		<MessageImages {images} />
		{#each references as reference, index (index)}
			<ReferenceCard {reference} />
		{/each}
		{#if !imageOnly}
			<Message.Content>
				<Bubble.Root variant="muted" align="end">
					<Bubble.Content><LearnerMarkdown {content} /></Bubble.Content>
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
			{#if onrevert}<RevertButton action="this message" {onrevert} />{/if}
		</div>
	</div>
</Message.Root>
