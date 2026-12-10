<script lang="ts">
	import { sessionFileContentUrl } from '#lib/api/client.js';
	import FileError from './file-error.svelte';
	import { fileName } from './preview.js';

	let {
		sessionId,
		path,
		reloadToken = 0,
		onclose
	}: { sessionId: string; path: string; reloadToken?: number; onclose: () => void } = $props();
	let failed = $state(false);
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
			src={sessionFileContentUrl(sessionId, path, reloadToken)}
			alt={fileName(path)}
			class="max-h-full max-w-full rounded-md border bg-muted/30 object-contain"
			onerror={() => (failed = true)}
		/>
	</div>
{/if}
