import type { SessionKind } from '#lib/api/client.js';
import { sessionKindChoices } from '#lib/components/new-session-query.js';
import {
	filterAfterCreating,
	readKindFilter,
	saveKindFilter,
	type KindFilter
} from './session-list-model.js';

/** The sidebar's saved session-kind filter, shared so creating a session can clear it. */
class SessionKindFilter {
	kinds = $state<KindFilter>(readKindFilter());

	set(kinds: KindFilter) {
		this.kinds = kinds;
		saveKindFilter(kinds);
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
	}
}

export const sessionKindFilter = new SessionKindFilter();
