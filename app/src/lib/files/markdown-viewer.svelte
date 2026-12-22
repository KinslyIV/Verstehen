<script lang="ts">
	import 'katex/dist/katex.min.css';
	import '#lib/markdown/markdown.css';
	import Nodes from '#lib/markdown/nodes.svelte';
	import { parseDocumentMarkdown } from '#lib/markdown/pipeline.js';
	import {
		folderFileContentPrefix,
		folderFileContentUrl,
		sessionFileContentPrefix,
		sessionFileContentUrl
	} from '#lib/api/client.js';
	import FileText from './file-text.svelte';
	import { resolveRelativeImagePath } from './preview.js';
	import { scrollState } from './scroll-state.js';

	let {
		sessionId,
		ownerKind = 'session',
		path,
		reloadToken = 0,
		scrollTop,
		onstatechange,
		onclose
	}: {
		sessionId: string;
		ownerKind?: 'session' | 'folder';
		path: string;
		reloadToken?: number;
		scrollTop?: number | null;
		onstatechange: (position: { scroll_top: number }) => void;
		onclose: () => void;
	} = $props();

	const prefix = $derived(
		ownerKind === 'folder'
			? folderFileContentPrefix(sessionId)
			: sessionFileContentPrefix(sessionId)
	);

	function imageUrl(src: string): string | null {
		const resolved = resolveRelativeImagePath(path, src);
		if (!resolved) return null;
		return ownerKind === 'folder'
			? folderFileContentUrl(sessionId, resolved, reloadToken)
			: sessionFileContentUrl(sessionId, resolved, reloadToken);
	}
</script>

<FileText {sessionId} {ownerKind} {path} {onclose}>
	{#snippet children(text)}
		{@const tree = parseDocumentMarkdown(text, prefix, imageUrl)}
		<div
			class="h-full overflow-y-auto px-5 py-4"
			data-testid="markdown-viewer"
			use:scrollState={{ top: scrollTop, onscroll: (top) => onstatechange({ scroll_top: top }) }}
		>
			<div class="markdown min-w-0 text-sm leading-7"><Nodes nodes={tree.children} /></div>
		</div>
	{/snippet}
</FileText>
