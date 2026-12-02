<script lang="ts">
	import { FileType } from '@lucide/svelte';
	import { fileName } from './preview.js';

	let {
		path,
		...viewState
	}: {
		sessionId: string;
		path: string;
		page?: number | null;
		zoom?: number | null;
		jumpToken?: number;
		onstatechange: (position: { page?: number; zoom?: number }) => void;
	} = $props();
</script>

<div
	class="flex h-full flex-col items-center justify-center gap-2 p-6 text-center"
	data-testid="pdf-viewer"
	data-page={viewState.page}
>
	<FileType class="size-6 text-muted-foreground" aria-hidden="true" />
	<p class="text-sm text-muted-foreground">PDF viewing for {fileName(path)} is coming soon.</p>
</div>
