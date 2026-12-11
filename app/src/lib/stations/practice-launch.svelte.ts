import { goto } from '$app/navigation';
import { resolve } from '$app/paths';
import { ApiError, createSession, type Station, type StationPlan } from '#lib/api/client.js';
import { models as modelCatalog } from '#lib/models/catalog.svelte.js';
import { slotsComplete } from '#lib/models/picks.js';
import { OPENING_FAILURE, stashOpening } from '#lib/session/opening.js';
import { practiceRequest } from './stations.js';

/** Station ids are local to a plan, so everything here is keyed by both. */
const keyOf = (plan: StationPlan, station: Station) => `${plan.session_id}/${station.id}`;

/** Starts Practice on one station at a time; a retry after a failure reuses the attempt's request id, so it makes no second session. */
export class PracticeLaunch {
	launching = $state<string>();
	setup = $state(false);
	failure = $state<{ key: string; message: string }>();

	private attempt: { key: string; requestId: string } | undefined;

	get busy(): boolean {
		return this.launching !== undefined;
	}

	isLaunching(plan: StationPlan, station: Station): boolean {
		return this.launching === keyOf(plan, station);
	}

	failureOf(plan: StationPlan, station: Station): string | undefined {
		return this.failure?.key === keyOf(plan, station) ? this.failure.message : undefined;
	}

	/** Opens the new session only while `isCurrent` holds; otherwise its opening waits for Resume. */
	async start(plan: StationPlan, station: Station, isCurrent: () => boolean): Promise<void> {
		if (this.busy) return;
		const key = keyOf(plan, station);
		this.launching = key;
		this.failure = undefined;
		try {
			const catalog = await modelCatalog.load();
			if (!catalog) throw new Error(modelCatalog.error ?? 'Models could not be loaded.');
			if (!slotsComplete(catalog.slots)) {
				this.setup = true;
				return;
			}
			if (this.attempt?.key !== key) this.attempt = { key, requestId: crypto.randomUUID() };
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
			this.attempt = undefined;
			if (isCurrent()) await goto(resolve('/(lesson)/session/[id]', { id: created.id }));
		} catch (cause) {
			if (cause instanceof ApiError && cause.code === 'models_not_configured') this.setup = true;
			else {
				const message =
					cause instanceof ApiError ? (cause.reason ?? cause.message) : OPENING_FAILURE;
				this.failure = { key, message };
			}
		} finally {
			this.launching = undefined;
		}
	}
}
