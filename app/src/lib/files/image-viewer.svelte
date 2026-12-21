<script lang="ts">
	import { folderFileContentUrl, sessionFileContentUrl } from '#lib/api/client.js';
	import FileError from './file-error.svelte';
	import { fileName } from './preview.js';

	let {
		sessionId,
		ownerKind = 'session',
		path,
		reloadToken = 0,
		onclose
	}: {
		sessionId: string;
		ownerKind?: 'session' | 'folder';
		path: string;
		reloadToken?: number;
		onclose: () => void;
	} = $props();
	let failed = $state(false);
	const src = $derived(
		ownerKind === 'folder'
			? folderFileContentUrl(sessionId, path, reloadToken)
			: sessionFileContentUrl(sessionId, path, reloadToken)
	);
</script>

{#if failed}
	<FileError
		message="This image could not be loaded. It may have been moved or deleted."
		onretry={() => (failed = false)}
		{onclose}
	/>
{:else}
	<div class="flex h-full items-center justify-center overflow-auto p-4" data-testid="image-viewer">
		<img
			{src}
			alt={fileName(path)}
			class="max-h-full max-w-full rounded-md border bg-muted/30 object-contain"
			onerror={() => (failed = true)}
		/>
	</div>
{/if}
