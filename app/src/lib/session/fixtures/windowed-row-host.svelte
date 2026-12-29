<script lang="ts">
	import * as Scroller from '#lib/components/ui/message-scroller/index.js';
	import TranscriptRow from '../transcript-row.svelte';
	/** `sent`: a later turn exists, so the long reply is no longer one of the kept rows. */
	let { sent }: { sent: boolean } = $props();
	const rowWindow = new Scroller.RowWindow();
	Scroller.setRowWindow(rowWindow);
	let viewport = $state<HTMLElement | null>(null);
	$effect(() => (viewport ? rowWindow.attach(viewport) : undefined));
</script>

<div class="flex h-100 flex-col">
	<Scroller.Provider>
		<Scroller.Root>
			<Scroller.Viewport bind:ref={viewport} aria-label="Conversation">
				<Scroller.Content>
					<TranscriptRow entryId="long" kept={!sent}>
						<Scroller.Item data-testid="long-reply">
							<div class="h-750">Long reply</div>
						</Scroller.Item>
					</TranscriptRow>
					<TranscriptRow entryId="newest" kept>
						<Scroller.Item><div class="h-750">Newest reply</div></Scroller.Item>
					</TranscriptRow>
					{#if sent}
						<TranscriptRow entryId="sent" kept>
							<Scroller.Item><div>Next message</div></Scroller.Item>
						</TranscriptRow>
					{/if}
				</Scroller.Content>
			</Scroller.Viewport>
		</Scroller.Root>
	</Scroller.Provider>
</div>
