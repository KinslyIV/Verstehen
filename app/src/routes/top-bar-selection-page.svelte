<script lang="ts">
	import SelectionToolbar from '#lib/components/selection-toolbar.svelte';

	function find() {
		const selection = window.getSelection();
		if (!selection?.rangeCount || selection.isCollapsed) return;
		return { range: selection.getRangeAt(0), text: selection.toString() };
	}
</script>

<!-- Text on the top edge with the selection toolbar, for the top bar tests. -->
<p data-testid="selectable" class="fixed top-0 left-4 m-0 text-xs">Selectable words</p>
<SelectionToolbar
	{find}
	canAsk
	canSideChat={() => true}
	sideChatDisabledReason="No side chat"
	onask={() => {}}
	onsidechat={() => {}}
/>
