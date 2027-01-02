<script lang="ts">
	import * as Scroller from '#lib/components/ui/message-scroller/index.js';
	import DeferredRow from '../deferred-row.svelte';
	let { eager }: { eager: boolean } = $props();
</script>

<div class="flex h-100 flex-col">
	<Scroller.Provider autoScroll>
		<Scroller.Root>
			<Scroller.Viewport aria-label="Conversation">
				<Scroller.Content>
					<DeferredRow deferred={false} {eager}>
						<Scroller.Item data-testid="long-reply">
							<div class="h-750">Long reply</div>
						</Scroller.Item>
					</DeferredRow>
					<DeferredRow deferred={false} eager>
						<Scroller.Item><div class="h-500">Newest reply</div></Scroller.Item>
					</DeferredRow>
				</Scroller.Content>
			</Scroller.Viewport>
		</Scroller.Root>
	</Scroller.Provider>
</div>
