<script lang="ts">
	import { MessageSquareText } from '@lucide/svelte';
	import { getGraphCodeSource, type ConversationSource } from '#lib/api/client.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';

	let { nodeId, sessionId, title }: { nodeId: string; sessionId: string; title: string } = $props();
	let source = $state<Promise<ConversationSource>>();
</script>

<Dialog.Root
	onOpenChange={(open) => {
		if (open) source = getGraphCodeSource(nodeId, sessionId);
	}}
>
	<Dialog.Trigger
		class="flex min-w-0 items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent"
	>
		<MessageSquareText class="size-3.5 shrink-0 text-muted-foreground" />
		<span class="truncate">{title}</span>
	</Dialog.Trigger>
	<Dialog.Content class="sm:max-w-2xl">
		<Dialog.Header>
			<Dialog.Title>Conversation source</Dialog.Title>
			<Dialog.Description>{title}</Dialog.Description>
		</Dialog.Header>
		<div class="max-h-[65dvh] space-y-4 overflow-y-auto">
			{#if source}
				{#await source}
					<p role="status" class="text-sm text-muted-foreground">Loading conversation…</p>
				{:then result}
					{#if result.excerpts.length === 0}
						<p class="text-sm text-muted-foreground">
							{result.missing_count
								? 'The recorded conversation source is unavailable.'
								: 'No conversation message was recorded for this source.'}
						</p>
					{:else}
						{#each result.excerpts as excerpt, index (index)}
							<div class="divide-y overflow-hidden rounded-md border">
								{#each excerpt as message, messageIndex (messageIndex)}
									<div class="space-y-1 px-3 py-2 {message.matched ? 'bg-accent' : ''}">
										<div class="text-xs font-medium text-muted-foreground">
											{message.role === 'learner' ? 'Learner' : 'Agent'}{message.matched
												? ' · Source message'
												: ''}
										</div>
										<p class="text-sm wrap-anywhere whitespace-pre-wrap">{message.text}</p>
									</div>
								{/each}
							</div>
						{/each}
						{#if result.missing_count}
							<p class="text-sm text-muted-foreground">Some recorded sources are unavailable.</p>
						{/if}
					{/if}
				{:catch}
					<p role="alert" class="text-sm text-destructive">
						Could not load the conversation source.
					</p>
				{/await}
			{/if}
		</div>
	</Dialog.Content>
</Dialog.Root>
