<script lang="ts">
	import { File, FileCode, FileText, FileType, Image } from '@lucide/svelte';
	import type { PreviewKind } from '#lib/api/client.js';

	let { kind }: { kind: PreviewKind | null | undefined } = $props();
	const Icon = $derived(
		kind === 'pdf'
			? FileType
			: kind === 'markdown'
				? FileText
				: kind === 'code'
					? FileCode
					: kind === 'image'
						? Image
						: File
	);
</script>

<Icon class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
