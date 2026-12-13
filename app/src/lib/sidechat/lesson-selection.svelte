<script lang="ts">
	import type { LessonReference } from '#lib/api/client.js';
	import SelectionToolbar from '#lib/components/selection-toolbar.svelte';
	import { selectedText, selectionSource } from './selection.js';

	let {
		viewport,
		canAsk,
		segmentFor,
		onask,
		onsidechat
	}: {
		viewport: HTMLElement | null;
		canAsk: boolean;
		segmentFor: (entryId: string) => string | undefined;
		onask: (reference: LessonReference) => void;
		onsidechat: (segmentId: string, quote: string) => void;
	} = $props();

	function find() {
		const source = viewport && selectionSource(window.getSelection(), viewport);
		const text = source && selectedText(source.range);
		if (!source || !text) return;
		return { ...source, text, segmentId: segmentFor(source.entryId) };
	}
</script>

<SelectionToolbar
	{find}
	{canAsk}
	canSideChat={(found) => found.segmentId !== undefined}
	sideChatDisabledReason="No side chat for this message"
	onask={({ entryId, text }) => onask({ entry_id: entryId, quote: text })}
	onsidechat={({ segmentId, text }) => onsidechat(segmentId!, text)}
/>
