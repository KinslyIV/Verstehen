<script lang="ts">
	import { ABORTED } from '#lib/abort.js';
	import type { Snippet } from 'svelte';
	import { readFolderFileText, readSessionFileText } from '#lib/api/client.js';
	import FileError from './file-error.svelte';

	let {
		sessionId,
		ownerKind = 'session',
		path,
		onclose,
		children
	}: {
		sessionId: string;
		ownerKind?: 'session' | 'folder';
		path: string;
		onclose: () => void;
		children: Snippet<[string]>;
	} = $props();
	type Load =
		| { status: 'loading' }
		| { status: 'ready'; text: string }
		| { status: 'error'; message: string };
	let load = $state<Load>({ status: 'loading' });
	let attempt = $state(0);

	$effect(() => {
		void attempt;
		const abort = new AbortController();
		const read = ownerKind === 'folder' ? readFolderFileText : readSessionFileText;
		read(sessionId, path, abort.signal)
			.then((text) => (load = { status: 'ready', text }))
			.catch((cause) => {
				if (!abort.signal.aborted)
					load = {
						status: 'error',
						message: cause instanceof Error ? cause.message : 'This file could not be read.'
					};
			});
		return () => abort.abort(ABORTED);
	});
</script>

{#if load.status === 'ready'}
	{@render children(load.text)}
{:else if load.status === 'error'}
	<FileError
		message={load.message}
		onretry={() => {
			load = { status: 'loading' };
			attempt++;
		}}
		{onclose}
	/>
{:else}
	<p class="p-4 text-xs text-muted-foreground">Loading…</p>
{/if}
