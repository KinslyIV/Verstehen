import { getContext, setContext } from 'svelte';

/** A transcript row: `deferred` mounts its items empty; `eager` lays them out at their real size at once. */
export interface RowState {
	entryId?: string;
	deferred: boolean;
	eager: boolean;
}

const rowStateKey = Symbol('row state');
export const getRowState = () => getContext<(() => RowState) | undefined>(rowStateKey);
export const setRowState = (state: () => RowState) => setContext(rowStateKey, state);
