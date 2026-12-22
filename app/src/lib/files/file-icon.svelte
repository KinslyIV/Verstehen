<script lang="ts">
	import { File, FileCode, FileText, FileType, Image } from '@lucide/svelte';
	import type { PreviewKind } from '#lib/api/client.js';
	import { cn } from '#lib/utils.js';

	let { kind, class: className }: { kind: PreviewKind | null | undefined; class?: string } =
		$props();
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

<Icon class={cn('size-4 shrink-0 text-muted-foreground', className)} aria-hidden="true" />
