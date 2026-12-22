import type { SessionKind } from '#lib/api/client.js';
import { sessionKindChoices } from '#lib/components/new-session-query.js';
import {
	filterAfterCreating,
	readKindFilter,
	readWaitingFilter,
	saveKindFilter,
	saveWaitingFilter,
	type KindFilter
} from './session-list-model.js';

/** The sidebar's saved session filters, shared so creating a session can clear filters that hide it. */
class SessionKindFilter {
	kinds = $state<KindFilter>(readKindFilter());
	waitingOnly = $state(readWaitingFilter());

	set(kinds: KindFilter) {
		this.kinds = kinds;
		saveKindFilter(kinds);
	}

	setWaitingOnly(waiting: boolean) {
		this.waitingOnly = waiting;
		saveWaitingFilter(waiting);
	}

	toggleWaitingOnly() {
		this.setWaitingOnly(!this.waitingOnly);
	}

	clear() {
		this.set([]);
		this.setWaitingOnly(false);
	}

	toggle(kind: SessionKind) {
		const chosen = this.kinds.includes(kind)
			? this.kinds.filter((item) => item !== kind)
			: [...this.kinds, kind];
		this.set(sessionKindChoices.map(({ mode }) => mode).filter((mode) => chosen.includes(mode)));
	}

	created(kind: SessionKind) {
		const next = filterAfterCreating(this.kinds, kind);
		if (next !== this.kinds) this.set(next);
		if (this.waitingOnly) this.setWaitingOnly(false);
	}
}

export const sessionKindFilter = new SessionKindFilter();
