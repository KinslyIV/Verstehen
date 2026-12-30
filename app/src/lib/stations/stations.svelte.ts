import { ABORTED } from '#lib/abort.js';
import { serialRead } from '#lib/graph/serial-read.js';
import {
	ApiError,
	getStationPlan,
	listStationLessons,
	type PlannedLesson,
	type StationPlan
} from '#lib/api/client.js';

const REREAD_EVENTS = ['verstehen:graph-changed', 'verstehen:sessions-changed'];

/** The page's reads: lessons with a plan and the selected plan, re-read on changes; a slower older response never wins. */
export class StationsState {
	lessons = $state.raw<PlannedLesson[]>();
	lessonsFailure = $state('');
	plan = $state.raw<StationPlan>();
	planFailure = $state('');
	planMissing = $state(false);

	private selected: string | undefined;
	private lifetime = new AbortController();
	private lessonsRequest = 0;
	private planRequest = 0;
	private planAbort: AbortController | undefined;

	constructor() {
		const rereadLessons = serialRead(() => this.readLessons());
		const rereadPlan = serialRead(() => this.readPlan());
		const reread = () => {
			void rereadLessons();
			void rereadPlan();
		};
		for (const name of REREAD_EVENTS) window.addEventListener(name, reread);
		this.lifetime.signal.addEventListener('abort', () => {
			for (const name of REREAD_EVENTS) window.removeEventListener(name, reread);
		});
		void this.readLessons();
	}

	/** Shows the plan of this lesson, or none. */
	select(sessionId: string | undefined): void {
		if (sessionId === this.selected) return;
		this.selected = sessionId;
		this.plan = undefined;
		this.planFailure = '';
		this.planMissing = false;
		void this.readPlan();
	}

	retry(): void {
		void this.readLessons();
		void this.readPlan();
	}

	dispose(): void {
		this.lifetime.abort(ABORTED);
		this.planAbort?.abort(ABORTED);
	}

	private async readLessons(): Promise<void> {
		const request = ++this.lessonsRequest;
		try {
			const lessons = await listStationLessons(this.lifetime.signal);
			if (request !== this.lessonsRequest) return;
			this.lessons = lessons;
			this.lessonsFailure = '';
		} catch (cause) {
			if (request === this.lessonsRequest && !this.lifetime.signal.aborted)
				this.lessonsFailure = (cause as Error).message;
		}
	}

	private async readPlan(): Promise<void> {
		const sessionId = this.selected;
		const request = ++this.planRequest;
		this.planAbort?.abort(ABORTED);
		if (sessionId === undefined) return;
		const abort = (this.planAbort = new AbortController());
		try {
			const plan = await getStationPlan(sessionId, abort.signal);
			if (request !== this.planRequest) return;
			this.plan = plan;
			this.planFailure = '';
			this.planMissing = false;
		} catch (cause) {
			if (request !== this.planRequest || abort.signal.aborted) return;
			if (cause instanceof ApiError && cause.status === 404) {
				this.plan = undefined;
				this.planMissing = true;
				this.planFailure = '';
			} else this.planFailure = (cause as Error).message;
		}
	}
}
