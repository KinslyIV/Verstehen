<script lang="ts">
	import type { CodePaneState } from '../layout.js';

	let {
		pane,
		onclose,
		onexited
	}: { pane: CodePaneState; onclose: () => void; onexited?: (code: number | null) => void } =
		$props();
</script>

<div
	data-testid="stub-pane"
	data-terminal-id={pane.terminalId ?? ''}
	data-exited={pane.exited ? (pane.exitCode ?? 'unknown') : undefined}
>
	<button type="button" aria-label={`Close pane ${pane.id}`} onclick={onclose}>close</button>
	<button type="button" aria-label={`Exit pane ${pane.id} cleanly`} onclick={() => onexited?.(0)}>
		exit 0
	</button>
	<button type="button" aria-label={`Exit pane ${pane.id} with 3`} onclick={() => onexited?.(3)}>
		exit 3
	</button>
</div>
