import type { InstallStep, SyncStatusResponse } from '#lib/api/client.js';

type SyncState = SyncStatusResponse['status'];
type StepState = InstallStep['status'];

export const syncStatusLabels: Record<SyncState, string> = {
	disabled: 'Disabled',
	idle: 'Synced',
	syncing: 'Syncing…',
	offline: 'Offline',
	update_required: 'Update required',
	error: 'Error'
};

export const syncBadgeLabels: Record<SyncState, string> = {
	...syncStatusLabels,
	error: 'Sync error'
};

export const syncDotClasses: Record<SyncState, string> = {
	disabled: 'bg-muted-foreground',
	idle: 'bg-emerald-500',
	syncing: 'bg-primary',
	offline: 'bg-amber-500',
	update_required: 'bg-amber-500',
	error: 'bg-destructive'
};

export const stepStatusLabels: Record<StepState, string> = {
	pending: 'Pending',
	running: 'Running…',
	done: 'Done',
	warning: 'Warning',
	failed: 'Failed'
};

export const stepStatusClasses: Record<StepState, string> = {
	pending: 'text-muted-foreground',
	running: 'text-primary',
	done: 'text-emerald-500',
	warning: 'text-amber-500',
	failed: 'text-destructive'
};
