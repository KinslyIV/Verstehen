<script lang="ts">
	import type { CodePaneState } from '../layout.js';

	let { pane, onclose }: { pane: CodePaneState; onclose: () => void } = $props();
</script>

<div data-testid="stub-pane" data-terminal-id={pane.terminalId ?? ''}>
	<button type="button" aria-label={`Close pane ${pane.id}`} onclick={onclose}>close</button>
</div>
