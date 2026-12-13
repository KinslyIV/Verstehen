<script lang="ts">
	import type { FileReference, PreviewKind } from '#lib/api/client.js';
	import SelectionToolbar from '#lib/components/selection-toolbar.svelte';
	import { fileSelection, referenceOf, sideQuote } from './file-selection.js';
	import { fileName } from './preview.js';

	let {
		viewport,
		path,
		kind,
		canAsk,
		askDisabledReason,
		canSideChat,
		onask,
		onsidechat
	}: {
		viewport: HTMLElement | null;
		path: string;
		kind: PreviewKind;
		canAsk: boolean;
		askDisabledReason?: string;
		canSideChat: boolean;
		onask: (reference: FileReference) => void;
		onsidechat: (quote: string) => void;
	} = $props();
	const name = $derived(fileName(path));
</script>

<SelectionToolbar
	find={() => (viewport ? fileSelection(window.getSelection(), viewport, kind) : undefined)}
	{canAsk}
	{askDisabledReason}
	canSideChat={() => canSideChat}
	sideChatDisabledReason="Side chat starts after the first lesson step"
	onask={(found) => onask(referenceOf(path, name, found))}
	onsidechat={(found) => onsidechat(sideQuote(name, found.page, found.text))}
/>
