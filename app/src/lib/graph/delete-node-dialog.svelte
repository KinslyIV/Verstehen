<script lang="ts">
	import { deleteGraphNode } from '#lib/api/client.js';
	import ConfirmDeleteDialog from './confirm-delete-dialog.svelte';
	import { nameList } from './delete-copy.js';

	let {
		nodes,
		onclose,
		ondeleted
	}: {
		nodes: { id: string; name: string }[];
		onclose: () => void;
		/** Called with the ids that were deleted, also after a partial run. */
		ondeleted: (ids: string[]) => void;
	} = $props();

	/** Deletes one node after another and stops at the first refusal. */
	async function deleteNodes() {
		const dead: string[] = [];
		try {
			for (const node of nodes) {
				await deleteGraphNode(node.id);
				dead.push(node.id);
			}
		} catch (cause) {
			if (dead.length > 0) ondeleted(dead);
			throw cause;
		}
		ondeleted(dead);
	}
</script>

<ConfirmDeleteDialog
	label="Delete node"
	testid="delete-node-dialog"
	prefix="node-"
	title={nodes.length === 1 ? 'Delete node?' : `Delete ${nodes.length} nodes?`}
	names={nameList(nodes.map((node) => node.name))}
	namesTestid="node-name-code"
	retry="alert"
	action={deleteNodes}
	{onclose}
>
	<p class="text-sm text-muted-foreground" data-testid="node-permanence-line">
		{nodes.length === 1
			? 'This permanently deletes the node — this cannot be undone.'
			: `This permanently deletes all ${nodes.length} nodes — this cannot be undone.`}
	</p>
	<p class="-mt-3 text-xs text-muted-foreground">
		Sessions, imported source records, and non-empty folders are kept.
	</p>
</ConfirmDeleteDialog>
