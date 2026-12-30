<script lang="ts" module>
	/** Views already loaded, so a later mount renders at once instead of blank for a tick. */
	const loaded = new WeakMap<() => Promise<unknown>, unknown>();
</script>

<script lang="ts" generics="View">
	import type { Snippet } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { settleOpenNotes } from '#lib/files/notes.svelte.js';

	let { load, children }: { load: () => Promise<{ default: View }>; children: Snippet<[View]> } =
		$props();

	const view = $derived(loaded.get(load) as View | undefined);
	const loading = $derived(
		view
			? undefined
			: load().then(
					(module) => {
						loaded.set(load, module.default);
						return module.default;
					},
					(cause) => {
						console.error(cause);
						throw cause;
					}
				)
	);

	/** Qt WebEngine remembers a failed import, so only a page reload asks for the chunk again. */
	async function reload() {
		await settleOpenNotes();
		location.reload();
	}
</script>

{#if view}
	{@render children(view)}
{:else}
	{#await loading then found}
		{@render children(found!)}
	{:catch}
		<div role="alert" class="flex items-center gap-2 p-4 text-sm">
			<p class="min-w-0 flex-1 text-destructive">This view couldn't be loaded.</p>
			<Button size="sm" variant="outline" onclick={() => void reload()}>Reload</Button>
		</div>
	{/await}
{/if}
