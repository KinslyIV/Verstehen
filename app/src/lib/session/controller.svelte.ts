import { ABORTED } from '#lib/abort.js';
import { lessonFocus } from '#lib/session/focus.js';
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import {
	abortSession,
	dismissQuestion,
	ApiError,
	getSession,
	getSessionCoverage,
	postInput,
	previewRewind,
	rewindSession,
	setArtifactView,
	steerSession,
	streamTurn,
	type Entry,
	type Reference,
	type DismissInput,
	type ModelPick,
	type QuestionAnswer,
	type RewindPreview,
	type SessionDetail,
	type TurnEvent,
	type TurnInput,
	type UserImage
} from '#lib/api/client.js';

import {
	needsContinuation,
	pendingQuestionOf,
	questionCallsOf,
	type PendingQuestion,
	type QuestionOccurrence
} from '#lib/questions/pending.js';
import { foldPracticeLedger } from '#lib/practice/ledger.js';
import {
	activeProblemOf,
	hasProblemCall,
	practiceGraphMetaOf,
	type ActiveProblem,
	type PracticeAction
} from '#lib/practice/state.js';
import { isNetworkFailure, live } from '#lib/api/live.svelte.js';
import { clientMode } from '#lib/api/connection.js';
import { models } from '#lib/models/catalog.svelte.js';
import { acceptsImages } from '#lib/models/picks.js';
import { ComposerImages, TEXT_ONLY_NOTICE, type ReadyImage } from './composer-images.svelte.js';
import {
	composerDraftSignature,
	deleteComposerDraft,
	readComposerDraft,
	returnToDraft,
	saveComposerDraft,
	sessionDraftKey,
	type ComposerDraft,
	type DockDraft
} from './composer-drafts.js';
import { isLeaving } from './leaving-sessions.js';
import { PRELOAD_FRESH_MS, type PreloadedSession } from './preload.js';
import { SessionFilesController } from '#lib/files/store.svelte.js';
import { SessionNotesController } from '#lib/files/notes.svelte.js';
import { CodeDemosController } from '#lib/code/demos.svelte.js';
import type { AttachImagesResult } from '#lib/plugins/types.js';
import { MAX_REFERENCES, sameReference } from '#lib/references/reference.js';
import { runPolledRead } from '#lib/graph/serial-read.js';
import { JobsFeed } from '#lib/jobs/feed.svelte.js';
import { sideJobMarker, sideJobQuestion } from '#lib/jobs/jobs.js';
import { LessonDemos } from '#lib/jobs/lesson-demos.svelte.js';
import { SideChatFeed } from '#lib/sidechat/feed.svelte.js';
import { failedResponseAtEnd } from './compaction.js';
import { unsentLoss, type Unsent } from './revert-losses.js';
import {
	changedSince,
	hasWork,
	joinQuotes,
	joinTexts,
	restoredInput,
	type FieldWork,
	type RestoredInput,
	type SentInput
} from './restored-input.js';
import { phaseTimeline } from '#lib/teaching/phases.js';
import { planFromResult, type Plan } from '#lib/teaching/plan.js';
import {
	dismissedAnswer,
	draftText,
	hasDraftWork,
	type QuestionDraft
} from '#lib/questions/question-core.js';

/** What each field holds unsent, by field. */
type FieldWorks = Record<string, FieldWork | undefined>;

/** What each side segment held unsent, with the thread id that held it. */
type SideSnapshot = Record<string, { threadId: string; work: FieldWork }>;

/** The composer's key among the fields; docks use their question key or problem call id. */
const COMPOSER = 'composer';

const SIDE_CHAT_NOT_STARTED = 'Side chat opens once the lesson has started.';

/** The open questions' keys and the active problem's call id. */
const dockOwnersOf = (entries: Entry[]): string[] =>
	[...questionCallsOf(entries).map(({ key }) => key), activeProblemOf(entries)?.toolCallId].filter(
		(owner) => owner !== undefined
	);

/** `next`, reusing the known object of each unchanged entry so its row is not derived again. */
function keepUnchanged(next: Entry[], known: Entry[]): Entry[] {
	const byId = new Map(known.map((entry) => [entry.entry_id, entry]));
	return next.map((entry) => {
		const old = byId.get(entry.entry_id);
		return old && JSON.stringify(old) === JSON.stringify(entry) ? old : entry;
	});
}

/** Own one mounted session thread's reactive state, send/attach recovery, and saved/live entry merge.
 * Disposal cancels this controller's reads and streams; the backend owns the running turn.
 */
export class SessionController {
	record = $state.raw<SessionDetail>();
	entries = $state.raw<Entry[]>([]);
	draft = $state('');
	/** Quoted passages waiting in the composer, sent with the next message or steer. */
	pendingReferences = $state<Reference[]>([]);
	/** Images attached in the composer, uploaded already and sent with the next message or steer. */
	readonly images = new ComposerImages();
	composerFocusToken = $state(0);
	/** Bumped when a quote lands in the open question's or problem's field, so it takes focus. */
	dockFocusToken = $state(0);
	busy = $state(false);
	/** Whether the model of the turn now running takes images; null when no turn is known to run. */
	private runAcceptsImages = $state<boolean | null>(null);
	loading = $state(true);
	error = $state<string | null>(null);
	notice = $state<string | null>(null);
	setupOpen = $state(false);
	modelMenuOpen = $state(false);
	streamingEntryId = $state<string>();
	completedToolCallIds = $state<readonly string[]>([]);
	private submittingQuestion = $state<string>();
	private questionDrafts = new SvelteMap<string, QuestionDraft>();
	/** Images attached in a question or problem dock, kept per question key or problem call id. */
	private dockImages: Record<string, ComposerImages> = {};
	/** Quotes for the open question or problem, kept per question key or problem call id. */
	private dockQuotes = new SvelteMap<string, Reference[]>();
	private automaticContinuationBlocked = false;
	onNewPlan?: () => void;
	private seenPlanResults = new SvelteSet<string>();
	private displayedPlanId?: string;
	plan = $state.raw<Plan>();
	questionArrival = $state({
		key: undefined as string | undefined,
		messageId: undefined as string | undefined,
		wasQuestion: false
	});
	questionCalls = $derived(questionCallsOf(this.record?.entries ?? []));
	pendingQuestion = $derived.by(() => {
		const pending = pendingQuestionOf(this.record?.entries ?? []);
		return pending?.key === this.submittingQuestion ? undefined : pending;
	});
	compacting = $derived(this.record?.compacting ?? false);
	/** The session's chosen model, or null while it has none. */
	modelPick = $derived<ModelPick | null>(
		this.record?.model_account && this.record.model_id
			? {
					account: this.record.model_account,
					model: this.record.model_id,
					thinking_level: this.record.thinking_level
				}
			: null
	);
	/** Whether the session's model takes images; true until the catalog says otherwise. */
	acceptsImages = $derived(acceptsImages(models.catalog, this.modelPick));
	/** Whether the composer may attach images: a running turn keeps the model it started with. */
	composerAcceptsImages = $derived(
		this.busy ? (this.runAcceptsImages ?? this.acceptsImages) : this.acceptsImages
	);
	isPractice = $derived(this.record?.kind === 'practice');
	isChat = $derived(this.record?.kind === 'chat');
	isCode = $derived(this.record?.kind === 'code');
	phases = $derived(phaseTimeline(this.entries));
	phase = $derived(this.phases.timeline.at(-1) ?? 'probe');
	/** The posed problem awaiting the learner; its dock replaces the composer. */
	activeProblem = $derived(this.isPractice ? activeProblemOf(this.entries) : undefined);
	practiceLedger = $derived(foldPracticeLedger(this.entries));
	practiceGraphMeta = $derived(practiceGraphMetaOf(this.entries));
	/** Between problems: the composer offers `Next problem →` (LearnHarness `nextReady`). */
	nextReady = $derived(
		this.isPractice &&
			!this.pendingQuestion &&
			!this.activeProblem &&
			!this.compacting &&
			!this.busy &&
			hasProblemCall(this.entries)
	);
	private thinkingDrafts = new SvelteMap<string, string>();
	/** The active problem's unsent thinking, kept per problem and restored when its send is refused. */
	get thinkingDraft(): string {
		const id = this.activeProblem?.toolCallId;
		return (id && this.thinkingDrafts.get(id)) || '';
	}
	set thinkingDraft(text: string) {
		const id = this.activeProblem?.toolCallId;
		if (id) this.thinkingDrafts.set(id, text);
	}
	/** The question or problem whose dock now owns quoting; none means the composer does. */
	dockOwner = $derived(this.pendingQuestion?.key ?? this.activeProblem?.toolCallId);
	/** The quotes in the field Ask now feeds: the open dock's, else the composer's. */
	activeReferences = $derived(
		this.dockOwner ? (this.dockQuotes.get(this.dockOwner) ?? []) : this.pendingReferences
	);
	canAddReference = $derived(this.activeReferences.length < MAX_REFERENCES);
	/** A failed reply behind a compaction cannot be retried (LearnHarness `failedTail`). */
	retryBlocked = $derived(
		failedResponseAtEnd(this.record?.entries ?? [])?.afterCompaction ?? false
	);
	readonly jobs: JobsFeed;
	readonly side: SideChatFeed;
	/** The attached files and viewer; desktop clients only. */
	files = $state.raw<SessionFilesController | null>(null);
	/** The learner's open Markdown notes; desktop clients only, never read by the tutor. */
	notes = $state.raw<SessionNotesController | null>(null);
	/** A Code session's demos from its agents; desktop clients only. */
	demos = $state.raw<CodeDemosController | null>(null);
	/** A teaching session's demos, read from its entries for the Demos tab. */
	lessonDemos = $state.raw<LessonDemos | null>(null);
	/** The open question's unsubmitted text, mirrored by the dock for side asks. */
	working = '';
	/** The open question's live draft, shared with its dock and kept until the question closes. */
	get openDraft(): QuestionDraft | undefined {
		const key = this.pendingQuestion?.key;
		return key ? this.questionDrafts.get(key) : undefined;
	}
	set openDraft(draft: QuestionDraft) {
		const key = this.pendingQuestion?.key;
		if (key) this.questionDrafts.set(key, draft);
	}
	private steers = $state<(SentInput & { id: string })[]>([]);
	/** Steers sent mid-turn that have not yet landed in the thread. */
	queuedSteers = $derived(
		this.steers.filter((steer) => !this.entries.some((entry) => entry.entry_id === steer.id))
	);
	private saved: Entry[] = [];
	private live: Entry[] = [];
	private lifetime = new AbortController();
	private coverageTimer: ReturnType<typeof setTimeout> | undefined;
	private consuming = false;
	private turnStream?: AbortController;
	private reverting = false;
	/** The input a revert puts back once the shortened history arrives; kept if its reply was lost.
	 * `confirmed` is what each field held when the learner agreed to lose it.
	 */
	private restoring?: {
		entryId: string;
		input: RestoredInput;
		confirmed: FieldWorks;
		confirmedSide: SideSnapshot;
	};
	/** The dock whose answer or thinking is being sent; it is not saved as a draft meanwhile. */
	private sendingDock = $state<string>();
	/** Docks restored from storage; they stay saved until the record says which are still open. */
	private readonly restoredDocks: string[];
	private lastSavedDraft: string;
	private readonly stopDraftSync: () => void;
	private readonly flushDraftOnHide = () => this.persistDraft();
	watchJobFocus(): () => void {
		return lessonFocus.watch(() => (this.record && !this.isCode ? this.id : null));
	}

	private preloaded: boolean;
	private preloadedAt: number | null;

	constructor(
		readonly id: string,
		initial?: SessionDetail | PreloadedSession,
		private pollMs = 500,
		private waitMaxMs = 30_000
	) {
		const savedDraft = readComposerDraft(sessionDraftKey(id));
		this.jobs = new JobsFeed(id, () => void this.synchronize());
		this.side = new SideChatFeed(
			id,
			() => this.record?.side_segments.current ?? null,
			() => (this.pendingQuestion ? this.working : ''),
			savedDraft?.side
		);
		if (savedDraft) {
			this.draft = savedDraft.text;
			this.pendingReferences = savedDraft.references;
			if (savedDraft.images.length) this.images.addRestored(savedDraft.images);
		}
		this.restoredDocks = Object.keys(savedDraft?.docks ?? {});
		for (const [owner, dock] of Object.entries(savedDraft?.docks ?? {})) {
			if (dock.answer) this.questionDrafts.set(owner, dock.answer);
			if (dock.thinking) this.thinkingDrafts.set(owner, dock.thinking);
			if (dock.references.length) this.dockQuotes.set(owner, dock.references);
			if (dock.images.length) this.dockImagesFor(owner).addRestored(dock.images);
		}
		this.lastSavedDraft = composerDraftSignature(
			savedDraft ?? { text: '', references: [], images: [] }
		);
		const initialRecord = initial && 'record' in initial ? initial.record : initial;
		this.preloaded = initialRecord !== undefined;
		this.preloadedAt = initial ? ('record' in initial ? initial.loadedAt : Date.now()) : null;
		if (initialRecord) {
			this.adoptRecord(initialRecord);
			this.applyLoadedTurn(initialRecord);
			this.loading = false;
		}
		this.stopDraftSync = $effect.root(() => {
			$effect(() => {
				this.persistDraft();
			});
		});
		if (typeof window !== 'undefined') window.addEventListener('pagehide', this.flushDraftOnHide);
	}

	/** Everything the session holds unsent; work already being sent is not a draft. */
	private unsentDraft(): ComposerDraft {
		const entryIds = this.record && this.entries.map((entry) => entry.entry_id);
		return {
			text: this.draft,
			references: [...this.pendingReferences],
			images: [...this.images.uploaded],
			docks: this.unsentDocks(),
			side: this.side.unsentDrafts(entryIds)
		};
	}

	/** What each open question or problem holds unsent. */
	private unsentDocks(): Record<string, DockDraft> {
		const owners = this.record
			? [...this.questionCalls.map(({ key }) => key), this.activeProblem?.toolCallId]
			: this.restoredDocks;
		const docks: Record<string, DockDraft> = {};
		for (const owner of owners) {
			const dock = owner && owner !== this.sendingDock ? this.dockDraft(owner) : undefined;
			if (owner && dock) docks[owner] = dock;
		}
		return docks;
	}

	private dockDraft(owner: string): DockDraft | undefined {
		const answer = this.questionDrafts.get(owner);
		const thinking = this.thinkingDrafts.get(owner);
		const references = this.dockQuotes.get(owner) ?? [];
		const images = this.dockImages[owner]?.uploaded ?? [];
		const written = (answer && hasDraftWork(answer)) || thinking?.trim();
		return written || references.length || images.length
			? { answer, thinking, references, images }
			: undefined;
	}

	private persistDraft(): void {
		const current = this.unsentDraft();
		if (this.isCode || isLeaving(this.id) || this.lifetime.signal.aborted) return;
		const signature = composerDraftSignature(current);
		if (signature === this.lastSavedDraft) return;
		saveComposerDraft(sessionDraftKey(this.id), current);
		this.lastSavedDraft = signature;
	}

	/** Saves work whose send failed after the learner left; false while the lesson is still open. */
	private returnAfterLeaving(unsent: Partial<ComposerDraft>): boolean {
		if (!this.lifetime.signal.aborted) return false;
		if (!isLeaving(this.id)) returnToDraft(sessionDraftKey(this.id), unsent);
		return true;
	}

	adoptRecord(record: SessionDetail): void {
		const ids = new SvelteSet(record.entries.map((entry) => entry.entry_id));
		const rewinds = (record.rewinds ?? 0) - (this.record?.rewinds ?? 0);
		const shortened = this.saved.some((entry) => !ids.has(entry.entry_id));
		if (rewinds < 0 || (shortened && rewinds === 0)) return;
		/** A lesson rewind ends the turn; a withdrawn queued message leaves it running. */
		const rewound = shortened || (rewinds > 0 && !record.turn_in_flight);
		const watched = this.record !== undefined && !rewound;
		const viewedSegment = this.side.segmentId;
		const firstLoad = !this.record;
		const restoring =
			rewinds > 0 && this.restoring && !ids.has(this.restoring.entryId)
				? this.restoring
				: undefined;
		const typedSince = restoring && this.workSince(restoring.confirmed);
		const sideTypedSince = restoring && this.sideWorkSince(restoring.confirmedSide);
		const entries = keepUnchanged(record.entries, [...this.saved, ...this.live]);
		this.record = {
			...record,
			entries,
			...(record.kind === 'code' && this.record && { coverage: this.record.coverage })
		};
		lessonFocus.refresh();
		this.runAcceptsImages = record.turn_in_flight
			? (record.running_accepts_images ?? this.runAcceptsImages)
			: null;
		if (!this.files && clientMode() !== 'remote') this.files = new SessionFilesController(this.id);
		if (!this.notes && clientMode() !== 'remote') this.notes = new SessionNotesController(this.id);
		if (!this.demos && record.kind === 'code' && clientMode() !== 'remote')
			this.demos = new CodeDemosController(this.id);
		this.saved = entries;
		if (firstLoad) this.side.leaveDeleted(ids, this.side.openSegment);
		if (rewound) {
			this.turnStream?.abort(ABORTED);
			this.live = [];
			this.steers = [];
			this.streamingEntryId = undefined;
			this.completedToolCallIds = [];
			this.side.leaveDeleted(ids, viewedSegment);
		}
		this.live = this.live.filter(
			(entry) => !ids.has(entry.entry_id) && (record.turn_in_flight || entry.kind !== 'tool_result')
		);
		this.entries = [...this.saved, ...this.live];
		if (!this.lessonDemos && record.kind === 'teach')
			this.lessonDemos = new LessonDemos(this.id, () => {
				const questions = new SvelteSet(
					this.side.threads.flatMap((thread) =>
						(thread.messages ?? []).map((message) => message.id)
					)
				);
				const demos = this.jobs.jobs.flatMap((job) => {
					const question = sideJobQuestion(job);
					const marker =
						question && questions.has(question) && job.kind === 'demo' && sideJobMarker(job);
					return marker ? [marker] : [];
				});
				return [...this.entries, ...demos];
			});
		this.updatePlan(watched);
		const pending = pendingQuestionOf(record.entries);
		if (pending?.key !== this.questionArrival.key) {
			this.questionArrival = {
				key: pending?.key,
				messageId: pending?.messageId,
				wasQuestion:
					pending !== undefined &&
					this.questionArrival.messageId !== undefined &&
					this.questionArrival.messageId === pending.messageId
			};
		}
		if (restoring && typedSince && sideTypedSince) {
			this.restoring = undefined;
			this.steers = this.steers.filter(({ id }) => id !== restoring.entryId);
			this.restore(restoring.input, typedSince);
			this.moveClosedWork(typedSince, dockOwnersOf(record.entries));
			this.moveClosedSideWork(sideTypedSince, ids);
		}
		if (this.questionDrafts.size) {
			const pendingKeys = questionCallsOf(record.entries).map(({ key }) => key);
			for (const key of this.questionDrafts.keys()) {
				if (!pendingKeys.includes(key)) this.questionDrafts.delete(key);
			}
		}
		if (this.dockQuotes.size || Object.keys(this.dockImages).length) {
			const open = dockOwnersOf(record.entries);
			for (const key of this.dockQuotes.keys()) {
				if (!open.includes(key)) this.dockQuotes.delete(key);
			}
			for (const [key, images] of Object.entries(this.dockImages)) {
				if (open.includes(key)) continue;
				images.clear();
				delete this.dockImages[key];
			}
		}
		const openDocks = dockOwnersOf(record.entries);
		if (this.sendingDock && !openDocks.includes(this.sendingDock)) this.sendingDock = undefined;
		/** The draft sync only follows image holders that exist when it runs. */
		for (const owner of openDocks) this.dockImagesFor(owner);
	}

	/** What reverting this action would delete; nothing changes yet. */
	previewRevert(entryId: string): Promise<RewindPreview> {
		return previewRewind(this.id, { entry_id: entryId });
	}

	/** The unsent drafts that reverting this action deletes with their field, or replaces. */
	unsentLosses(entryId: string): string[] {
		const ids = this.entries.map((entry) => entry.entry_id);
		const at = ids.indexOf(entryId);
		const deleted = at < 0 ? [] : ids.slice(at);
		const { message, thinking } = this.inputOf(entryId);
		const questions = this.questionCalls.filter((call) => deleted.includes(call.messageId));
		const problem = this.activeProblem;
		const problems = [
			thinking?.problemCallId,
			problem && deleted.includes(problem.entryId) ? problem.toolCallId : undefined
		].filter((id, index, all) => id !== undefined && all.indexOf(id) === index) as string[];
		return [
			...(message ? unsentLoss('Your unsent message', [this.unsentMessage()]) : []),
			...unsentLoss(
				'Your unsent answer to the open question',
				questions.map(({ key }) => this.unsentInDock(key, this.hasUnsentAnswer(key))),
				'answer'
			),
			...unsentLoss(
				'Your unsent work on the problem',
				problems.map((id) => this.unsentInDock(id, !!this.thinkingDrafts.get(id)?.trim()))
			),
			...unsentLoss(
				'Unsent side questions in deleted side threads',
				deleted
					.filter((id): id is string => id !== undefined)
					.map((id) => this.side.unsentIn(this.side.threadIdFor(id)))
			)
		];
	}

	private unsentMessage(): Unsent {
		return {
			written: !!this.draft.trim(),
			quotes: this.pendingReferences.length,
			images: this.images.items.length
		};
	}

	private unsentInDock(owner: string, written: boolean): Unsent {
		return {
			written,
			quotes: this.dockQuotes.get(owner)?.length ?? 0,
			images: this.dockImages[owner]?.items.length ?? 0
		};
	}

	private hasUnsentAnswer(key: string): boolean {
		const draft = this.questionDrafts.get(key);
		return !!draft && hasDraftWork(draft);
	}

	/** What the composer and each open dock hold now. */
	private openWork(): FieldWorks {
		const work: FieldWorks = {
			[COMPOSER]: {
				text: this.draft,
				references: [...this.pendingReferences],
				images: [...this.images.items]
			}
		};
		const questions = Object.fromEntries(
			questionCallsOf(this.entries).map(({ key, question }) => [key, question])
		);
		for (const owner of dockOwnersOf(this.entries)) {
			const answer = this.questionDrafts.get(owner);
			work[owner] = {
				text: answer ? draftText(answer, questions[owner]) : (this.thinkingDrafts.get(owner) ?? ''),
				references: [...(this.dockQuotes.get(owner) ?? [])],
				images: [...(this.dockImages[owner]?.items ?? [])]
			};
		}
		return work;
	}

	/** The fields changed since the learner confirmed losing what they held. */
	private workSince(confirmed: FieldWorks): FieldWorks {
		return Object.fromEntries(
			Object.entries(this.openWork()).filter(
				([owner, work]) => work && changedSince(work, confirmed[owner])
			)
		);
	}

	/** What each side segment holds unsent now, remembering saved thread ids across refreshes. */
	private openSideWork(confirmed?: SideSnapshot): SideSnapshot {
		const snapshot: SideSnapshot = {};
		for (const entry of this.entries) {
			const id = entry.entry_id;
			if (!id) continue;
			const current = this.side.workForSegment(id, confirmed?.[id]?.threadId);
			if (hasWork(current.work) || current.threadId !== `side_${id}` || confirmed?.[id]) {
				snapshot[id] = current;
			}
		}
		return snapshot;
	}

	/** Side segments whose unsent work changed since confirmation. */
	private sideWorkSince(confirmed: SideSnapshot): SideSnapshot {
		return Object.fromEntries(
			Object.entries(this.openSideWork(confirmed)).filter(([id, entry]) =>
				changedSince(entry.work, confirmed[id]?.work)
			)
		);
	}

	/** The input that reverting this action puts back: a queued message's, or a saved one's. */
	private inputOf(entryId: string): RestoredInput {
		const steer = this.queuedSteers.find(({ id }) => id === entryId);
		return steer ? { message: steer, answers: [] } : restoredInput(this.entries, entryId);
	}

	/** Reverts a confirmed action and puts its input back. Returns a new preview if the history changed. */
	async revert(
		entryId: string,
		version: string,
		requestId: string,
		extract = false
	): Promise<RewindPreview | null> {
		const input =
			this.restoring?.entryId === entryId ? this.restoring.input : this.inputOf(entryId);
		this.restoring = {
			entryId,
			input,
			confirmed: this.openWork(),
			confirmedSide: this.openSideWork()
		};
		this.reverting = true;
		let committed = false;
		try {
			const target = { entry_id: entryId };
			const stale = await rewindSession(this.id, requestId, target, version, extract);
			if (stale) {
				this.restoring = undefined;
				return stale;
			}
			committed = true;
			this.automaticContinuationBlocked = false;
			const record = await this.refresh();
			this.restoring = undefined;
			if (!record.turn_in_flight) this.error = record.turn_error ?? this.savedFailure(record);
			return null;
		} catch (error) {
			if (!committed && error instanceof ApiError) this.restoring = undefined;
			throw error;
		} finally {
			this.reverting = false;
		}
	}

	/** Puts reverted input back, replacing the confirmed draft but joining anything typed since. */
	private restore({ message, thinking, answers }: RestoredInput, typedSince: FieldWorks): void {
		const typedIn = (owner: string) => typedSince[owner]?.text ?? '';
		if (message) {
			const added = typedSince[COMPOSER];
			this.draft = joinTexts(message.text, typedIn(COMPOSER));
			this.pendingReferences = joinQuotes(message.references, added?.references ?? []);
			if (added) this.images.putFirst(message.images);
			else this.images.replaceWith(message.images);
		}
		if (thinking) {
			const owner = thinking.problemCallId;
			this.thinkingDrafts.set(owner, joinTexts(thinking.text, typedIn(owner)));
			this.restoreToDock(owner, thinking.references, thinking.images, typedSince[owner]);
		}
		for (const { key, draft, references, images } of answers) {
			this.questionDrafts.set(key, draft);
			this.restoreToDock(key, references, images);
		}
	}

	/** Keeps work added since the confirmation when its question or problem is gone: the composer takes it. */
	private moveClosedWork(typedSince: FieldWorks, open: string[]): void {
		for (const [owner, work] of Object.entries(typedSince)) {
			if (!work || owner === COMPOSER || open.includes(owner)) continue;
			this.draft = joinTexts(this.draft, work.text);
			this.pendingReferences = joinQuotes(this.pendingReferences, work.references);
			this.images.takeOver(this.dockImagesFor(owner));
		}
	}

	/** Keeps side work added since the confirmation when its segment is gone: the composer takes it. */
	private moveClosedSideWork(
		typedSince: SideSnapshot,
		surviving: ReadonlySet<string | undefined>
	): void {
		for (const [segmentId, { threadId, work }] of Object.entries(typedSince)) {
			if (surviving.has(segmentId)) continue;
			this.draft = joinTexts(this.draft, work.text);
			this.pendingReferences = joinQuotes(this.pendingReferences, work.references);
			const images = this.side.takeSegmentDraft(threadId);
			if (images) this.images.takeOver(images);
		}
	}

	/** Moves focus to the field that now takes input. */
	focusInput(): void {
		if (this.dockOwner) this.dockFocusToken++;
		else this.composerFocusToken++;
	}

	private restoreToDock(
		owner: string,
		references: Reference[],
		images: UserImage[],
		added?: FieldWork
	): void {
		this.dockQuotes.set(owner, joinQuotes(references, added?.references ?? []));
		if (added) this.dockImagesFor(owner).putFirst(images);
		else this.dockImagesFor(owner).replaceWith(images);
	}

	private updatePlan(watched: boolean): void {
		for (let i = this.entries.length - 1; i >= 0; i--) {
			const entry = this.entries[i]!;
			const id = entry.entry_id;
			if (!id) continue;
			if (id === this.displayedPlanId) return;
			const plan = planFromResult(entry);
			if (!plan) continue;
			this.displayedPlanId = id;
			this.plan = plan;
			if (watched && !this.seenPlanResults.has(id)) this.onNewPlan?.();
			this.seenPlanResults.add(id);
			return;
		}
		this.displayedPlanId = undefined;
		this.plan = undefined;
	}

	async refresh(): Promise<SessionDetail> {
		const record = await getSession(this.id, this.lifetime.signal);
		this.adoptRecord(record);
		return record;
	}

	private savedFailure(record: SessionDetail): string | null {
		return failedResponseAtEnd(record.entries)?.errorText ?? null;
	}

	async synchronize(): Promise<void> {
		if (this.loading || this.lifetime.signal.aborted) return;
		try {
			if (!this.isCode) void this.jobs.refresh();
			const record = await this.refresh();
			if (record.kind === 'code' || this.busy) return;
			this.error = record.turn_error ?? this.savedFailure(record);
			if (record.turn_in_flight) void this.attach();
			else await this.sendAutomaticInput();
		} catch (error) {
			if (!isNetworkFailure(error)) this.fail(error);
		}
	}

	private applyLoadedTurn(record: SessionDetail): void {
		if (record.kind === 'code') return;
		this.busy = record.turn_in_flight;
		if (!this.busy) this.runAcceptsImages = null;
		this.error = record.turn_error ?? this.savedFailure(record);
	}

	async load(): Promise<void> {
		try {
			if (this.preloaded) {
				const stale = this.preloadedAt !== null && Date.now() - this.preloadedAt > PRELOAD_FRESH_MS;
				this.preloaded = false;
				if (stale) {
					if (!this.isCode && this.busy) void this.attach();
					void this.synchronize();
					return;
				}
			} else {
				this.applyLoadedTurn(await this.refresh());
			}
			if (this.isCode) return;
			if (this.busy) void this.attach();
		} catch (error) {
			this.fail(error);
		} finally {
			this.loading = false;
		}
		if (this.isCode) return;
		await this.sendAutomaticInput();
	}

	private async sendAutomaticInput(): Promise<void> {
		if (
			this.busy ||
			this.compacting ||
			this.error ||
			this.record?.turn_in_flight ||
			this.setupOpen ||
			this.notice ||
			this.lifetime.signal.aborted ||
			this.reverting ||
			this.record?.awaiting_learner ||
			questionCallsOf(this.saved).length > 0
		)
			return;
		if (!this.automaticContinuationBlocked && needsContinuation(this.saved))
			await this.submit({ type: 'continue' });
	}

	private fail(error: unknown): void {
		if (this.lifetime.signal.aborted) return;
		this.automaticContinuationBlocked = true;
		this.error = error instanceof Error ? error.message : String(error);
	}

	private apply(event: TurnEvent): void {
		if (event.type === 'error') this.error = event.error_text ?? 'An error occurred.';
		if (event.type === 'context_update') this.adoptContext(event.entries ?? []);
		if (!event.message) return;
		const message = event.message;
		this.streamingEntryId = event.type === 'message_end' ? undefined : message.entry_id;
		this.completedToolCallIds =
			event.type === 'message_update' ? (event.completed_tool_call_ids ?? []) : [];
		if (this.saved.some((entry) => entry.entry_id === message.entry_id)) return;
		const index = this.live.findIndex((entry) => entry.entry_id === message.entry_id);
		this.live = index < 0 ? [...this.live, message] : this.live.with(index, message);
		const results = (event.results ?? []).filter(
			(result) => !this.entries.some((entry) => entry.entry_id === result.entry_id)
		);
		this.live.push(...results);
		this.entries = [...this.saved, ...this.live];
		if (results.length) this.updatePlan(true);
	}

	private adoptContext(entries: Entry[]): void {
		const added = entries.filter(
			(entry) => ![...this.saved, ...this.live].some((known) => known.entry_id === entry.entry_id)
		);
		if (!added.length) return;
		const streaming = this.live.findIndex((entry) => entry.entry_id === this.streamingEntryId);
		const at = streaming < 0 ? this.live.length : streaming;
		this.live = this.live.toSpliced(at, 0, ...added);
		this.entries = [...this.saved, ...this.live];
	}

	/** Follows the running turn's stream; after a network failure it waits, then reattaches. */
	async attach(): Promise<void> {
		if (this.consuming || this.lifetime.signal.aborted) return;
		this.consuming = true;
		this.busy = true;
		try {
			let strikes = 0;
			let outages = 0;
			while (strikes < 2) {
				if (this.lifetime.signal.aborted) return;
				this.live = [];
				this.streamingEntryId = undefined;
				this.completedToolCallIds = [];
				this.entries = [...this.saved];
				const stream = new AbortController();
				this.turnStream = stream;
				const stopStream = () => stream.abort(ABORTED);
				const stopOnResume = live.onResume(stopStream);
				this.lifetime.signal.addEventListener('abort', stopStream);
				let done = false;
				try {
					done = await streamTurn(
						this.id,
						(event) => {
							if (!stream.signal.aborted) this.apply(event);
						},
						stream.signal,
						() => live.markDown(this, false)
					);
				} catch (error) {
					if (this.lifetime.signal.aborted) throw error;
					if (stream.signal.aborted) continue;
					if (isNetworkFailure(error)) {
						await this.awaitNetwork(outages++);
						continue;
					}
					if (strikes === 1) throw error;
				} finally {
					stopOnResume();
					this.lifetime.signal.removeEventListener('abort', stopStream);
				}
				let record: SessionDetail;
				try {
					record = await this.refresh();
				} catch (error) {
					if (this.lifetime.signal.aborted || !isNetworkFailure(error)) throw error;
					await this.awaitNetwork(outages++);
					continue;
				}
				live.markDown(this, false);
				outages = 0;
				if (!record.turn_in_flight) {
					this.error = record.turn_error ?? this.savedFailure(record);
					this.busy = false;
					this.runAcceptsImages = null;
					return;
				}
				strikes = done ? 0 : strikes + 1;
			}
			throw new Error('The connection dropped before the turn completed.');
		} catch (error) {
			this.fail(error);
			this.busy = false;
			this.runAcceptsImages = null;
		} finally {
			live.markDown(this, false);
			this.streamingEntryId = undefined;
			this.completedToolCallIds = [];
			this.turnStream = undefined;
			this.consuming = false;
		}
	}

	private async awaitNetwork(attempt: number): Promise<void> {
		live.markDown(this, true);
		await live.wait(attempt, this.lifetime.signal);
	}

	async send(type: 'text' | 'retry' = 'text'): Promise<void> {
		if (this.loading || this.compacting) return;
		if (type === 'text') {
			if (!this.draft.trim() && this.images.items.length === 0) return;
			if (this.pendingReferences.length > MAX_REFERENCES) return;
			if (this.images.blocked) return;
			if (!this.composerAcceptsImages && this.images.items.length > 0) return;
		}
		if (this.busy) {
			if (type === 'text') await this.steer();
			return;
		}
		if (type !== 'text') {
			await this.submit({ type });
			return;
		}
		const sent = this.images.take();
		await this.submit(
			{
				type,
				text: this.draft,
				...(this.pendingReferences.length > 0 && { references: [...this.pendingReferences] }),
				...(sent.length > 0 && { images: sent.map((item) => item.image) })
			},
			true,
			sent
		);
	}

	/** Steer the running turn; a refused steer (the turn just ended) is sent as a normal message. */
	private async steer(): Promise<void> {
		const text = this.draft;
		const references = [...this.pendingReferences];
		const sent = this.images.take();
		const images = sent.map((item) => item.image);
		const steer = { id: `steer_${crypto.randomUUID()}`, text, references, images };
		this.draft = '';
		this.pendingReferences = [];
		this.steers.push(steer);
		try {
			await steerSession(this.id, steer.id, text, references, images);
			this.images.release(sent);
		} catch (error) {
			this.steers = this.steers.filter((queued) => queued.id !== steer.id);
			if (
				error instanceof ApiError &&
				error.status === 409 &&
				images.length > 0 &&
				!this.acceptsImages
			) {
				this.restoreSubmission(text, references, sent);
				this.images.notice = TEXT_ONLY_NOTICE;
				await this.refresh().catch(() => {});
			} else if (error instanceof ApiError && error.status === 409)
				await this.submit(
					{
						type: 'text',
						text,
						...(references.length > 0 && { references }),
						...(images.length > 0 && { images })
					},
					false,
					sent
				);
			else {
				this.restoreSubmission(text, references, sent);
				this.fail(error);
			}
		}
	}

	/** Puts a failed message back in the composer without discarding what was typed since. */
	private restoreSubmission(text: string, references: Reference[], sent: ReadyImage[] = []): void {
		const images = sent.map((item) => item.image);
		if (this.returnAfterLeaving({ text, references, images })) return;
		this.images.restore(sent);
		this.draft = joinTexts(text, this.draft);
		this.pendingReferences = joinQuotes(references, this.pendingReferences);
	}

	/** Quotes into the open question's or problem's field, else into the composer. */
	addReference(reference: Reference): void {
		if (!this.canAddReference) return;
		const owner = this.dockOwner;
		const quotes = owner ? [...this.activeReferences] : this.pendingReferences;
		if (!quotes.some((known) => sameReference(known, reference))) quotes.push(reference);
		if (owner) {
			this.dockQuotes.set(owner, quotes);
			this.dockFocusToken++;
		} else this.composerFocusToken++;
	}

	removeReference(index: number): void {
		const owner = this.dockOwner;
		if (!owner) this.pendingReferences.splice(index, 1);
		else
			this.dockQuotes.set(
				owner,
				this.activeReferences.filter((_, i) => i !== index)
			);
	}

	/** Forgets the quotes a submit just delivered; quotes added while it was in flight stay. */
	private releaseQuotes(owner: string | undefined, sent: Reference[]): void {
		if (!owner || !sent.length) return;
		const kept = (this.dockQuotes.get(owner) ?? []).filter(
			(quote) => !sent.some((delivered) => sameReference(delivered, quote))
		);
		if (kept.length) this.dockQuotes.set(owner, kept);
		else this.dockQuotes.delete(owner);
	}

	/** Replaces some fields of the loaded record; the record is never changed in place. */
	patchRecord(changes: Partial<SessionDetail>): void {
		if (this.record) this.record = { ...this.record, ...changes };
	}

	choosePick(pick: ModelPick): void {
		this.patchRecord({
			model_account: pick.account,
			model_id: pick.model,
			thinking_level: pick.thinking_level
		});
		this.notice = null;
	}

	/** Sends a demo's error to the teacher, as the card's Send to teacher does. */
	sendDemoError(text: string): void {
		this.draft = text;
		void this.send();
	}

	setInverted(entryId: string, inverted: boolean): void {
		this.patchRecord({ artifact_views: { ...this.record?.artifact_views, [entryId]: inverted } });
		void setArtifactView(this.id, entryId, inverted).catch(() => {});
	}

	getQuestionDraft(key: string): QuestionDraft | undefined {
		return this.questionDrafts.get(key);
	}

	/** The images attached in the dock of this question key or problem call id. */
	dockImagesFor(owner: string): ComposerImages {
		return (this.dockImages[owner] ??= new ComposerImages());
	}

	/** Attaches images to the open question/practice dock if one is active, else the composer. */
	attachToActiveInput(files: File[]): AttachImagesResult {
		if (!files.length) return { ok: false, reason: 'No images to attach.' };
		if (this.isCode) return { ok: false, reason: 'Code sessions do not accept image attachments.' };
		if (this.pendingQuestion) {
			const bucket = this.dockImagesFor(this.pendingQuestion.key);
			bucket.add(files, this.composerAcceptsImages);
			return bucket.notice
				? { ok: false, reason: bucket.notice }
				: { ok: true, target: 'question' };
		}
		if (this.activeProblem) {
			const bucket = this.dockImagesFor(this.activeProblem.toolCallId);
			bucket.add(files, this.composerAcceptsImages);
			return bucket.notice
				? { ok: false, reason: bucket.notice }
				: { ok: true, target: 'practice' };
		}
		this.images.add(files, this.composerAcceptsImages);
		return this.images.notice
			? { ok: false, reason: this.images.notice }
			: { ok: true, target: 'composer' };
	}

	/** Attaches images to the side conversation the learner has open, else the current step's. */
	attachToSideChat(files: File[]): AttachImagesResult {
		if (this.isCode) return { ok: false, reason: 'Code sessions do not have Side Chat.' };
		if (!this.side.openSegment) this.side.openCurrent();
		if (!this.side.segmentId) return { ok: false, reason: SIDE_CHAT_NOT_STARTED };
		const { images } = this.side;
		images.add(files, this.acceptsImages);
		return images.notice ? { ok: false, reason: images.notice } : { ok: true, target: 'side-chat' };
	}

	/** Asks about a picture: attaches it where Ask feeds and cites its source, or does neither. */
	askWithImage(picture: File, reference: Reference): AttachImagesResult {
		if (!this.canAddReference) return { ok: false, reason: `Max ${MAX_REFERENCES} quotes` };
		const result = this.attachToActiveInput([picture]);
		if (result.ok) this.addReference(reference);
		return result;
	}

	/** Opens the current step's side thread with a picture and its source line, if it is accepted. */
	sideChatWithImage(picture: File, quote: string): AttachImagesResult {
		const segment = this.record?.side_segments.current;
		if (!segment) return { ok: false, reason: SIDE_CHAT_NOT_STARTED };
		const images = this.side.imagesFor(this.side.threadIdFor(segment));
		images.add([picture], this.acceptsImages);
		if (images.notice) return { ok: false, reason: images.notice };
		this.side.open(segment, quote);
		return { ok: true, target: 'side-chat' };
	}

	/** Whether a dock's images may be sent now: all uploaded, and a model that reads them. */
	private dockImagesReady(images: ComposerImages): boolean {
		return !images.blocked && (this.composerAcceptsImages || images.items.length === 0);
	}

	async answerQuestion(
		pending: PendingQuestion,
		answer: QuestionAnswer,
		draft: QuestionDraft
	): Promise<void> {
		if (this.busy || this.compacting || pending.key !== this.pendingQuestion?.key) return;
		const images = this.dockImagesFor(pending.key);
		if (!this.dockImagesReady(images)) return;
		this.questionDrafts.set(pending.key, draft);
		this.submittingQuestion = pending.key;
		const references = this.dockQuotes.get(pending.key) ?? [];
		const sent = images.take();
		try {
			await this.submit(
				{
					type: 'answer',
					tool_call_id: pending.toolCallId,
					answer: {
						...answer,
						...(references.length > 0 && { references: [...references] }),
						...(sent.length > 0 && { images: sent.map((item) => item.image) })
					}
				},
				true,
				sent,
				images
			);
		} finally {
			this.submittingQuestion = undefined;
		}
	}

	async retryQuestion(occurrence: QuestionOccurrence): Promise<void> {
		if (this.busy || this.compacting) return;
		await this.submit({
			type: 'retry-question',
			tool_call_id: occurrence.toolCallId,
			message_id: occurrence.messageId,
			content_index: occurrence.contentIndex
		});
	}

	async dismissPending(pending: PendingQuestion): Promise<void> {
		if (pending.key !== this.pendingQuestion?.key) return;
		this.submittingQuestion = pending.key;
		try {
			await this.dismiss({
				tool_call_id: pending.toolCallId,
				answer: dismissedAnswer(pending.question.kind, pending.question.question)
			});
		} finally {
			this.submittingQuestion = undefined;
		}
	}

	async dismissProblem(problem: ActiveProblem): Promise<void> {
		if (problem.toolCallId !== this.activeProblem?.toolCallId) return;
		await this.dismiss({ problem_call_id: problem.toolCallId });
	}

	async sendThinking(action: PracticeAction = 'submit'): Promise<void> {
		const problem = this.activeProblem;
		const text = this.thinkingDraft.trim();
		if (!problem || this.loading || this.busy || this.compacting) return;
		const images = this.dockImagesFor(problem.toolCallId);
		if (!this.dockImagesReady(images)) return;
		if (action === 'submit' && !text && images.items.length === 0) return;
		if (action === 'ask' && !text) return;
		const references = this.dockQuotes.get(problem.toolCallId) ?? [];
		const sent = images.take();
		await this.submit(
			{
				type: 'thinking',
				text,
				problem_call_id: problem.toolCallId,
				...(action !== 'submit' && { action }),
				...(references.length > 0 && { references: [...references] }),
				...(sent.length > 0 && { images: sent.map((item) => item.image) })
			},
			action !== 'hint',
			sent,
			images
		);
	}

	async sendNext(): Promise<void> {
		if (this.nextReady && !this.loading) await this.submit({ type: 'next' });
	}

	async sendWrapUp(): Promise<void> {
		if (
			!this.isPractice ||
			this.activeProblem ||
			this.loading ||
			this.busy ||
			this.compacting ||
			this.practiceLedger.problemsAttempted === 0
		)
			return;
		await this.submit({ type: 'wrap_up' });
	}

	private async dismiss(input: DismissInput): Promise<void> {
		const wasBusy = this.busy;
		this.busy = true;
		this.runAcceptsImages ??= this.acceptsImages;
		this.error = null;
		try {
			const parked = await dismissQuestion(this.id, input, this.lifetime.signal);
			if (input.problem_call_id) {
				this.thinkingDrafts.delete(input.problem_call_id);
				this.dockQuotes.delete(input.problem_call_id);
			}
			if (parked) {
				try {
					await abortSession(this.id);
				} catch (error) {
					if (!(error instanceof ApiError) || error.status !== 409) throw error;
				}
			}
			const record = await this.refresh();
			if (record.turn_in_flight) await this.attach();
		} catch (error) {
			this.fail(error);
		} finally {
			if (!this.consuming && (!wasBusy || !this.record?.turn_in_flight)) {
				this.busy = false;
				this.runAcceptsImages = null;
			}
		}
	}

	/** Posts one input; `sent` images return to `images` when it is refused. */
	private async submit(
		input: TurnInput,
		clearDraft = true,
		sent: ReadyImage[] = [],
		images: ComposerImages = this.images
	): Promise<void> {
		if (input.type !== 'continue') this.automaticContinuationBlocked = false;
		const text = input.type === 'text' ? (input.text ?? '') : '';
		const thinkingId = input.type === 'thinking' ? input.problem_call_id : undefined;
		const thinking = thinkingId ? this.thinkingDrafts.get(thinkingId) : undefined;
		const references = input.type === 'text' ? (input.references ?? []) : [];
		const quotesOwner =
			input.type === 'thinking' ? (thinkingId ?? undefined) : this.submittingQuestion;
		const quotesSent =
			(input.type === 'answer' ? input.answer?.references : input.references) ?? [];
		if (clearDraft && input.type === 'text') {
			this.draft = '';
			this.pendingReferences = [];
		}
		this.sendingDock = clearDraft ? quotesOwner : undefined;
		const failureBeforeRetry = input.type === 'retry' ? this.error : null;
		this.error = null;
		this.notice = null;
		this.busy = true;
		this.runAcceptsImages = this.acceptsImages;
		let accepted = false;
		try {
			const deadline = Date.now() + this.waitMaxMs;
			for (;;) {
				try {
					await postInput(this.id, input);
					break;
				} catch (error) {
					if (!(error instanceof ApiError) || error.status !== 409 || Date.now() >= deadline)
						throw error;
					do {
						await new Promise((resolve) => setTimeout(resolve, this.pollMs));
						if (Date.now() >= deadline) throw error;
					} while ((await this.refresh()).turn_in_flight);
				}
			}
			accepted = true;
			if (input.type === 'thinking') this.sendingDock = undefined;
			if (input.type === 'answer' || input.type === 'thinking')
				this.releaseQuotes(quotesOwner, quotesSent);
			images.release(sent);
			if (clearDraft && thinkingId && this.thinkingDrafts.get(thinkingId) === thinking)
				this.thinkingDrafts.delete(thinkingId);
			try {
				sessionStorage.removeItem(`verstehen.opening.${this.id}`);
			} catch {
				/* Canonical entries prevent a second opening send. */
			}
			const record = await this.refresh();
			if (record.turn_in_flight) await this.attach();
			else {
				this.error = record.turn_error ?? this.savedFailure(record);
				this.busy = false;
				this.runAcceptsImages = null;
			}
		} catch (error) {
			if (!accepted) this.sendingDock = undefined;
			if (!accepted && input.type === 'text') this.restoreSubmission(text, references, sent);
			else if (!accepted) {
				images.restore(sent);
				const dock = quotesOwner && this.dockDraft(quotesOwner);
				if (dock) this.returnAfterLeaving({ docks: { [quotesOwner]: dock } });
			}
			this.automaticContinuationBlocked = true;
			if (error instanceof ApiError && error.code === 'models_not_configured') {
				this.setupOpen = true;
				this.error = failureBeforeRetry;
			} else if (error instanceof ApiError && error.code === 'model_unavailable') {
				this.error = failureBeforeRetry;
				this.notice = error.reason ?? error.message;
				this.modelMenuOpen = true;
			} else this.fail(error);
			if (accepted) {
				this.busy = false;
				await this.attach();
			}
		} finally {
			if (!this.consuming && !accepted) {
				this.busy = false;
				this.runAcceptsImages = null;
			}
		}
	}

	async stop(): Promise<void> {
		if (!this.busy) return;
		try {
			await abortSession(this.id);
		} catch (error) {
			if (!(error instanceof ApiError) || error.status !== 409) this.fail(error);
		}
	}
	/** Rereads the coverage, one read at a time, so the newest answer lands last. */
	private readonly coveragePoll = runPolledRead(
		async () => {
			try {
				const coverage = await getSessionCoverage(this.id, this.lifetime.signal);
				this.patchRecord({ coverage });
			} catch {
				/* The poll or the next refresh carries the coverage. */
			}
		},
		() => this.record?.coverage?.running === true
	);
	readonly refreshCoverage = () => this.coveragePoll.load();

	/** Refetches only the coverage when an extraction or graph change may have moved it. */
	scheduleCoverage(): void {
		clearTimeout(this.coverageTimer);
		this.coverageTimer = setTimeout(() => void this.refreshCoverage(), 250);
	}

	dispose(): void {
		this.stopDraftSync();
		if (typeof window !== 'undefined')
			window.removeEventListener('pagehide', this.flushDraftOnHide);
		if (isLeaving(this.id)) deleteComposerDraft(sessionDraftKey(this.id));
		else this.persistDraft();
		clearTimeout(this.coverageTimer);
		this.coveragePoll.stop();
		this.jobs.dispose();
		this.side.dispose();
		this.files?.dispose();
		this.notes?.dispose();
		this.demos?.dispose();
		this.lessonDemos?.dispose();
		this.images.clear();
		for (const images of Object.values(this.dockImages)) images.clear();
		this.lifetime.abort(ABORTED);
	}
}
