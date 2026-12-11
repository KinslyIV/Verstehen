import { goto } from '$app/navigation';
import { resolve } from '$app/paths';
import { ApiError, createSession, type Station, type StationPlan } from '#lib/api/client.js';
import { models as modelCatalog } from '#lib/models/catalog.svelte.js';
import { slotsComplete } from '#lib/models/picks.js';
import { OPENING_FAILURE, stashOpening } from '#lib/session/opening.js';
import { practiceRequest } from './stations.js';

/** Starts Practice on one station at a time; a retry after a failure reuses the attempt's request id, so it makes no second session. */
export class PracticeLaunch {
	launching = $state<string>();
	setup = $state(false);
	failure = $state<{ stationId: string; message: string }>();

	private attempt: { stationId: string; requestId: string } | undefined;

	get busy(): boolean {
		return this.launching !== undefined;
	}

	async start(plan: StationPlan, station: Station): Promise<void> {
		if (this.busy) return;
		this.launching = station.id;
		this.failure = undefined;
		try {
			const catalog = await modelCatalog.load();
			if (!catalog) throw new Error(modelCatalog.error ?? 'Models could not be loaded.');
			if (!slotsComplete(catalog.slots)) {
				this.setup = true;
				return;
			}
			if (this.attempt?.stationId !== station.id)
				this.attempt = { stationId: station.id, requestId: crypto.randomUUID() };
			const { title, graphContext, opening } = practiceRequest(plan, station);
			const created = await createSession(
				title,
				null,
				graphContext,
				'practice',
				undefined,
				this.attempt.requestId
			);
			stashOpening(created.id, opening);
			await goto(resolve('/(lesson)/session/[id]', { id: created.id }));
			this.attempt = undefined;
		} catch (cause) {
			if (cause instanceof ApiError && cause.code === 'models_not_configured') this.setup = true;
			else {
				const message =
					cause instanceof ApiError ? (cause.reason ?? cause.message) : OPENING_FAILURE;
				this.failure = { stationId: station.id, message };
			}
		} finally {
			this.launching = undefined;
		}
	}
}
