import { goto } from '$app/navigation';
import { resolve } from '$app/paths';
import { createSession, type Station, type StationPlan } from '#lib/api/client.js';
import { launchFailure, modelsReady, needsModelSetup, stashOpening } from '#lib/session/opening.js';
import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
import { practiceRequest } from './stations.js';

/** Station ids are local to a plan, so everything here is keyed by both. */
const keyOf = (plan: StationPlan, station: Station) => `${plan.session_id}/${station.id}`;

/** Starts Practice on one station at a time; a retry after a failure reuses the attempt's request id, so it makes no second session. */
export class PracticeLaunch {
	launching = $state<string>();
	setup = $state(false);
	failure = $state<{ key: string; message: string }>();

	private requestIds: Record<string, string> = {};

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
			if (!(await modelsReady())) {
				this.setup = true;
				return;
			}
			const requestId = (this.requestIds[key] ??= crypto.randomUUID());
			const { title, folderId, graphContext, opening } = practiceRequest(plan, station);
			const created = await createSession(
				title,
				null,
				graphContext,
				'practice',
				folderId,
				requestId
			);
			sessionKindFilter.created('practice');
			stashOpening(created.id, opening);
			delete this.requestIds[key];
			if (isCurrent()) await goto(resolve('/(lesson)/session/[id]', { id: created.id }));
		} catch (cause) {
			if (needsModelSetup(cause)) this.setup = true;
			else this.failure = { key, message: launchFailure(cause) };
		} finally {
			this.launching = undefined;
		}
	}
}
