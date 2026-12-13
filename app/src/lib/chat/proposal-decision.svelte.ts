import { SvelteSet } from 'svelte/reactivity';
import { ApiError, type ProposalOutcome, type ToolResult } from '#lib/api/client.js';

export type ProposalAction = 'apply' | 'dismiss';

/** One proposal card's unticked items, pending request and outcome; a saved outcome wins over the reply. */
export class ProposalDecision {
	readonly unticked = new SvelteSet<string>();
	pending = $state<ProposalAction>();
	error = $state<string | null>(null);
	#replied = $state.raw<ProposalOutcome>();
	#card: () => { result: ToolResult; saved?: ProposalOutcome };

	constructor(card: () => { result: ToolResult; saved?: ProposalOutcome }) {
		this.#card = card;
	}

	readonly outcome = $derived.by(() => {
		const { result, saved } = this.#card();
		return (
			saved ?? (this.#replied?.tool_call_id === result.tool_call_id ? this.#replied : undefined)
		);
	});

	tick(id: string, checked: boolean): void {
		if (checked) this.unticked.delete(id);
		else this.unticked.add(id);
	}

	/** Sends one decision at a time; resolves to the reply, or undefined when it failed or was ignored. */
	async decide(
		action: ProposalAction,
		send: () => Promise<ProposalOutcome>
	): Promise<ProposalOutcome | undefined> {
		if (this.pending) return;
		this.pending = action;
		this.error = null;
		try {
			return (this.#replied = await send());
		} catch (cause) {
			this.error =
				cause instanceof ApiError
					? cause.message
					: "Couldn't reach Verstehen. Reload to check whether this was saved, then try again.";
		} finally {
			this.pending = undefined;
		}
	}
}

/** A proposal's summary and items when every item passes `readable`; otherwise undefined. */
export function parseProposalDetails<T>(
	details: Record<string, unknown> | undefined,
	readable: (item: unknown) => boolean
): T | undefined {
	const items = details?.items;
	if (typeof details?.summary !== 'string' || !Array.isArray(items) || !items.length) return;
	return items.every(readable) ? (details as T) : undefined;
}
