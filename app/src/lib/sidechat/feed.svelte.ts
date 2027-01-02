import { ABORTED } from '#lib/abort.js';
import { scheduleCleanup } from '#lib/layout/idle-cleanup.js';
import {
	ApiError,
	askSideChat,
	getSideChats,
	previewRewind,
	rewindSession,
	setSideChatShare,
	stopSideChat,
	streamSideChat,
	type RewindPreview,
	type SideExchange,
	type SideStreamEvent,
	type SideThread,
	type UserImage
} from '#lib/api/client.js';
import { isNetworkFailure, live } from '#lib/api/live.svelte.js';
import { returnToDraft, sessionDraftKey, type SideDrafts } from '#lib/session/composer-drafts.js';
import { isLeaving } from '#lib/session/leaving-sessions.js';
import { ComposerImages } from '#lib/session/composer-images.svelte.js';
import { unsentLoss, type Unsent } from '#lib/session/revert-losses.js';
import { changedSince, joinTexts, type FieldWork } from '#lib/session/restored-input.js';
import { LiveVoice } from './live-voice.svelte.js';
import { canRetry, hasHistory } from './thread.js';

interface Connection {
	threadId: string;
	controller: AbortController;
}

/** One session's side conversations: the viewed thread, drafts, and the running answer's stream.
 * `current` is the segment the lesson is in; `working` is the open question's unsubmitted text.
 */
export class SideChatFeed {
	threads = $state.raw<SideThread[]>([]);
	/** Thread id → streamed answer text, for every answer still running. */
	live = $state.raw<Record<string, string>>({});
	errors = $state.raw<Record<string, string>>({});
	drafts = $state.raw<Record<string, string>>({});
	/** Thread id → the Send to main choice for a thread that is not saved yet. */
	pendingShare = $state.raw<Record<string, boolean>>({});
	/** The segment the learner opened; with none, the view follows the current segment. */
	openSegment = $state<string>();
	pendingQuote = $state<string>();
	focusToken = $state(0);
	segmentId = $derived.by(() => this.openSegment ?? this.current() ?? undefined);
	thread = $derived(this.threads.find((thread) => thread.anchor.entry_id === this.segmentId));
	threadId = $derived(this.thread?.id ?? (this.segmentId ? `side_${this.segmentId}` : undefined));
	messages = $derived(this.thread?.messages ?? []);
	answering = $derived(this.threadId !== undefined && this.threadId in this.live);
	streamText = $derived(this.threadId ? (this.live[this.threadId] ?? '') : '');
	error = $derived(this.threadId ? this.errors[this.threadId] : undefined);
	draft = $derived(this.threadId ? (this.drafts[this.threadId] ?? '') : '');
	shareWithTutor = $derived(
		this.thread?.share_with_tutor ?? this.pendingShare[this.threadId ?? ''] ?? true
	);
	/** The viewed thread's attached images; each thread keeps its own until the feed is disposed. */
	images = $derived(this.imagesFor(this.threadId ?? ''));
	offCurrent = $derived.by(() => this.segmentId !== undefined && this.segmentId !== this.current());
	canClose = $derived(this.openSegment !== undefined || this.pendingQuote !== undefined);
	canRetryAnswer = $derived(!this.answering && canRetry(this.messages));
	/** The live voice conversation; it ends with the feed. */
	readonly voice: LiveVoice;
	private imageDrafts: Record<string, ComposerImages> = {};
	private threadsLoaded = false;
	/** Thread id → the question being sent there; it is not saved as a draft meanwhile. */
	private sending = $state.raw<Record<string, string>>({});
	private shareSaves = $state.raw<
		Record<string, { confirmed: boolean; wanted: boolean; settled: Promise<void> }>
	>({});
	private connection?: Connection;
	private lifetime = new AbortController();
	private revision = 0;
	private refreshNumber = 0;
	/** The question a revert puts back, kept if the server's reply was lost, and the draft it may replace. */
	private restoring?: { threadId: string; question: SideExchange; confirmed: FieldWork };
	private uncertain?: {
		segment: string;
		text: string;
		quote?: string;
		imageKey: string;
		requestId: string;
	};

	constructor(
		private sessionId: string,
		private current: () => string | null,
		private working: () => string,
		saved?: SideDrafts
	) {
		this.voice = new LiveVoice(sessionId, () => this.reloadAfterLive());
		for (const [threadId, { text, images, share }] of Object.entries(saved?.threads ?? {})) {
			this.drafts = { ...this.drafts, [threadId]: text };
			if (share !== undefined) this.pendingShare = { ...this.pendingShare, [threadId]: share };
			if (images.length) this.imagesFor(threadId).addRestored(images);
		}
		if (saved?.quote) {
			this.openSegment = saved.quote.segment;
			this.pendingQuote = saved.quote.text;
		}
	}

	/** Every thread's unsent work, for saving; with `entryIds`, only threads whose segment is there. */
	unsentDrafts(entryIds?: (string | undefined)[]): SideDrafts | undefined {
		/** Reading the viewed holder makes the draft sync follow images added to it later. */
		void this.images.uploaded;
		const threads: SideDrafts['threads'] = {};
		for (const id of Object.keys({ ...this.drafts, ...this.imageDrafts, ...this.pendingShare })) {
			if (!id || (entryIds && !this.isAnchored(id, entryIds))) continue;
			const text = this.drafts[id] === this.sending[id] ? '' : (this.drafts[id] ?? '');
			const images = this.imageDrafts[id]?.uploaded ?? [];
			const share = this.pendingShare[id];
			if (text.trim() || images.length || (share !== undefined && !(id in this.sending)))
				threads[id] = { text, images, ...(share !== undefined && { share }) };
		}
		const quote =
			this.pendingQuote && this.segmentId && !(this.threadId! in this.sending)
				? { segment: this.segmentId, text: this.pendingQuote }
				: undefined;
		if (!quote && !Object.keys(threads).length) return undefined;
		return { threads, ...(quote && { quote }) };
	}

	/** Whether a thread's segment still exists; a saved thread counts until the threads are read. */
	private isAnchored(threadId: string, entryIds: (string | undefined)[]): boolean {
		const thread = this.threads.find((known) => known.id === threadId);
		if (thread) return entryIds.includes(thread.anchor.entry_id);
		return !this.threadsLoaded || entryIds.includes(threadId.replace(/^side_/, ''));
	}

	hasHistory(segmentId: string): boolean {
		return hasHistory(this.threads, segmentId);
	}

	/** Open one segment's thread, optionally with a selected passage waiting to be asked about. */
	open(segmentId: string, quote?: string): void {
		if (segmentId !== this.segmentId || quote) this.pendingQuote = quote;
		this.openSegment = segmentId;
		this.attachViewed();
		this.requestFocus();
	}

	goToCurrentStep(): void {
		const current = this.current();
		if (current) this.open(current);
	}

	/** Show the current segment's thread (Ctrl+J); a quote waiting in another thread is dropped. */
	openCurrent(): void {
		if (this.offCurrent) this.pendingQuote = undefined;
		this.openSegment = undefined;
		this.attachViewed();
		this.requestFocus();
	}

	close(): void {
		this.openSegment = undefined;
		this.pendingQuote = undefined;
		this.attachViewed();
	}

	requestFocus(): void {
		this.focusToken++;
	}

	setDraft(text: string): void {
		if (this.threadId) this.drafts = { ...this.drafts, [this.threadId]: text };
	}

	setShareWithTutor(value: boolean): void {
		if (this.thread) void this.saveShare(this.thread.id, value);
		else if (this.threadId && this.segmentId) {
			this.voice.setShare(this.segmentId, value);
			this.pendingShare = { ...this.pendingShare, [this.threadId]: value };
		}
	}

	/** Send the draft with the viewed thread's attached images (or `explicitImages`); the draft and
	 * images are cleared only once the question is saved.
	 */
	async send(explicitImages?: UserImage[]): Promise<boolean> {
		if (this.answering) return false;
		const sentFrom = this.threadId;
		const text = this.draft;
		const target = this.images;
		const taken = explicitImages ? [] : target.take();
		const images = explicitImages ?? taken.map((item) => item.image);
		const { segmentId: segment, pendingQuote: quote } = this;
		const share = sentFrom ? this.pendingShare[sentFrom] : undefined;
		if (sentFrom) this.sending = { ...this.sending, [sentFrom]: text };
		const asked = !text.trim() && images.length === 0 ? false : await this.ask(text, false, images);
		if (sentFrom) this.sending = withoutKey(this.sending, sentFrom);
		if (asked) target.release(taken);
		else target.restore(taken);
		if (!asked && this.lifetime.signal.aborted && sentFrom && !isLeaving(this.sessionId)) {
			const unsent = { text: this.drafts[sentFrom] ?? '', images: taken.map((item) => item.image) };
			returnToDraft(sessionDraftKey(this.sessionId), {
				side: {
					threads: { [sentFrom]: { ...unsent, ...(share !== undefined && { share }) } },
					...(segment && quote && { quote: { segment, text: quote } })
				}
			});
		}
		if (asked && sentFrom && this.drafts[sentFrom] === text) {
			this.drafts = { ...this.drafts, [sentFrom]: '' };
		}
		return asked;
	}

	get canStartLive(): boolean {
		const segment = this.current();
		return (
			segment !== null &&
			!this.shareSaves[this.threadIdFor(segment)] &&
			this.voice.status === 'idle'
		);
	}

	startLive(): Promise<void> {
		const segmentId = this.current();
		if (!segmentId || !this.canStartLive) return Promise.resolve();
		const threadId = this.threadIdFor(segmentId);
		const shareWithTutor =
			this.threads.find((thread) => thread.id === threadId)?.share_with_tutor ??
			this.pendingShare[threadId] ??
			true;
		return this.voice.start({
			segmentId,
			shareWithTutor,
			shares: Object.fromEntries(
				Object.entries(this.pendingShare).map(([id, value]) => [id.slice('side_'.length), value])
			),
			pendingShares: () => Object.values(this.shareSaves).map((save) => save.settled)
		});
	}

	retry(): Promise<boolean> {
		return this.ask('', true);
	}

	async ask(text: string, retry = false, images: UserImage[] = []): Promise<boolean> {
		const segment = this.segmentId;
		const threadId = this.threadId;
		if (!segment || !threadId || this.answering) return false;
		if (!text.trim() && !retry && images.length === 0) return false;
		const quote = this.pendingQuote;
		const imageKey = images.map((image) => image.sha256).join();
		const previous = this.uncertain;
		const requestId =
			previous?.segment === segment &&
			previous.text === text &&
			previous.quote === quote &&
			previous.imageKey === imageKey
				? previous.requestId
				: `ask_${crypto.randomUUID().replaceAll('-', '')}`;
		this.uncertain = { segment, text, quote, imageKey, requestId };
		this.connection?.controller.abort(ABORTED);
		this.connection = undefined;
		this.revision++;
		this.errors = withoutKey(this.errors, threadId);
		this.live = { ...this.live, [threadId]: '' };
		const working = segment === this.current() ? this.working() : '';
		try {
			const thread = await askSideChat(this.sessionId, {
				...(this.thread
					? { thread_id: threadId }
					: { anchor: { entry_id: segment }, share_with_tutor: this.shareWithTutor }),
				text,
				quotes: quote ? [quote] : [],
				...(images.length > 0 && { images }),
				request_id: requestId,
				...(retry ? { retry: true, thread_id: threadId } : {}),
				...(working ? { working } : {})
			});
			if (this.lifetime.signal.aborted) return true;
			this.adopt(thread);
			const share = this.pendingShare[threadId];
			this.pendingShare = withoutKey(this.pendingShare, threadId);
			if (share !== undefined && share !== thread.share_with_tutor)
				void this.saveShare(thread.id, share);
			if (this.pendingQuote === quote) this.pendingQuote = undefined;
			this.attach(thread.id);
			return true;
		} catch (error) {
			if (!this.lifetime.signal.aborted) {
				this.live = withoutKey(this.live, threadId);
				this.fail(threadId, error);
			}
			return false;
		}
	}

	/** What reverting this side question would delete; nothing changes yet. */
	previewRevert(threadId: string, exchangeId: string): Promise<RewindPreview> {
		return previewRewind(this.sessionId, { entry_id: exchangeId, thread_id: threadId });
	}

	/** The thread id for a segment: its saved thread's id, else the unsaved key. */
	threadIdFor(segmentId: string): string {
		return (
			this.threads.find((thread) => thread.anchor.entry_id === segmentId)?.id ?? `side_${segmentId}`
		);
	}

	/** What this thread's composer holds unsent; a waiting quote belongs to the viewed thread. */
	unsentIn(threadId: string): Unsent {
		return {
			written: !!this.drafts[threadId]?.trim(),
			quotes: this.threadId === threadId && this.pendingQuote ? 1 : 0,
			images: this.imageDrafts[threadId]?.items.length ?? 0
		};
	}

	/** The unsent work for a segment's thread, keyed by the thread id that holds it. */
	workForSegment(segmentId: string, knownThreadId?: string): { threadId: string; work: FieldWork } {
		const threadId = this.draftKeyFor(segmentId, knownThreadId);
		const quote = this.segmentId === segmentId ? this.pendingQuote?.trim() : undefined;
		return {
			threadId,
			work: {
				text: this.drafts[threadId] ?? '',
				references: quote ? [{ entry_id: segmentId, quote }] : [],
				images: [...(this.imageDrafts[threadId]?.items ?? [])]
			}
		};
	}

	/** Drops one thread's draft and returns its image holder so the composer can take over uploads. */
	takeSegmentDraft(threadId: string): ComposerImages | undefined {
		if (threadId in this.drafts) this.drafts = withoutKey(this.drafts, threadId);
		const images = this.imageDrafts[threadId];
		delete this.imageDrafts[threadId];
		return images;
	}

	/** The active draft key for a segment, falling back to `knownThreadId` if its thread just vanished. */
	private draftKeyFor(segmentId: string, knownThreadId?: string): string {
		const saved = this.threads.find((thread) => thread.anchor.entry_id === segmentId)?.id;
		if (saved) return saved;
		const unsaved = `side_${segmentId}`;
		const hasStored = (id: string) =>
			!!this.drafts[id]?.trim() || (this.imageDrafts[id]?.items.length ?? 0) > 0;
		if (hasStored(unsaved)) return unsaved;
		if (knownThreadId && hasStored(knownThreadId)) return knownThreadId;
		return knownThreadId ?? unsaved;
	}

	/** The unsent side question that reverting one in this thread replaces. */
	unsentLosses(threadId: string): string[] {
		return unsentLoss('Your unsent side question', [this.unsentIn(threadId)]);
	}

	/** Reverts a confirmed side question, replacing its thread's draft. Returns a new preview if it changed. */
	async revert(
		threadId: string,
		exchangeId: string,
		version: string,
		requestId: string
	): Promise<RewindPreview | null> {
		const thread = this.threads.find((known) => known.id === threadId);
		const sent = thread?.messages?.find((message) => message.id === exchangeId);
		const question =
			sent ?? (this.restoring?.question.id === exchangeId ? this.restoring.question : undefined);
		this.restoring = question && { threadId, question, confirmed: this.workIn(threadId) };
		const target = { entry_id: exchangeId, thread_id: threadId };
		try {
			const stale = await rewindSession(this.sessionId, requestId, target, version);
			if (stale) {
				this.restoring = undefined;
				return stale;
			}
		} catch (error) {
			if (error instanceof ApiError) this.restoring = undefined;
			throw error;
		}
		if (this.connection?.threadId === threadId) {
			this.connection.controller.abort(ABORTED);
			this.connection = undefined;
		}
		this.uncertain = undefined;
		this.live = withoutKey(this.live, threadId);
		this.errors = withoutKey(this.errors, threadId);
		this.revision++;
		this.restoreReverted();
		await this.refresh();
		return null;
	}

	/** A saved call makes its thread, so the unsaved thread's Send to main choice is spent. */
	private async reloadAfterLive(): Promise<void> {
		await this.refresh();
		for (const { anchor } of this.threads)
			this.pendingShare = withoutKey(this.pendingShare, `side_${anchor.entry_id}`);
	}

	private workIn(threadId: string): FieldWork {
		const quote = this.threadId === threadId ? this.pendingQuote : undefined;
		return {
			text: this.drafts[threadId] ?? '',
			references: quote ? [{ entry_id: threadId, quote }] : [],
			images: [...(this.imageDrafts[threadId]?.items ?? [])]
		};
	}

	/** Puts the reverted question back, replacing the confirmed draft but joining one changed since.
	 * Inline the quote when its thread is offscreen or a newer quote occupies the composer.
	 */
	private restoreReverted(): void {
		if (!this.restoring) return;
		const { threadId, question, confirmed } = this.restoring;
		this.restoring = undefined;
		const work = this.workIn(threadId);
		const images = this.imagesFor(threadId);
		const quote = question.quotes?.[0];
		const changed = changedSince(work, confirmed);
		const useQuoteSlot = this.threadId === threadId && !(changed && work.references.length);
		const quoted = !useQuoteSlot && quote ? `${quote.replace(/^/gm, '> ')}\n\n` : '';
		const text = joinTexts(`${quoted}${question.text}`, changed ? work.text : '');
		this.drafts = { ...this.drafts, [threadId]: text };
		if (changed) images.putFirst(question.images ?? []);
		else images.replaceWith(question.images ?? []);
		if (useQuoteSlot) this.pendingQuote = quote;
	}

	/** After a revert, stop viewing the `viewed` segment, and drop its quote, if its message is gone. */
	leaveDeleted(entryIds: ReadonlySet<string | undefined>, viewed: string | undefined): void {
		if (viewed && !entryIds.has(viewed)) this.close();
	}

	async stop(): Promise<void> {
		if (!this.threadId) return;
		try {
			await stopSideChat(this.sessionId, this.threadId);
		} catch {
			/* The answer already finished; the next change announcement shows it. */
		}
	}

	async refresh(): Promise<void> {
		const request = ++this.refreshNumber;
		const before = this.revision;
		try {
			const { threads, answering } = await getSideChats(this.sessionId, this.lifetime.signal);
			if (
				this.lifetime.signal.aborted ||
				request !== this.refreshNumber ||
				before !== this.revision
			)
				return;
			this.threadsLoaded = true;
			this.threads = threads;
			this.live = answering;
			if (this.restoring && !this.hasQuestion(this.restoring)) this.restoreReverted();
			this.attachViewed();
		} catch {
			/* The next side-chats-changed announcement reads again. */
		}
	}

	dispose(): void {
		this.lifetime.abort(ABORTED);
		this.voice.dispose();
		this.connection?.controller.abort(ABORTED);
		for (const draft of Object.values(this.imageDrafts)) draft.clear();
		this.imageDrafts = {};
	}

	private hasQuestion({
		threadId,
		question
	}: {
		threadId: string;
		question: SideExchange;
	}): boolean {
		const thread = this.threads.find((known) => known.id === threadId);
		return !!thread?.messages?.some((message) => message.id === question.id);
	}

	/** The images attached in this thread's composer, whether or not it is the one viewed. */
	imagesFor(key: string): ComposerImages {
		return (this.imageDrafts[key] ??= new ComposerImages());
	}

	private async saveShare(threadId: string, value: boolean): Promise<void> {
		this.pendingShare = withoutKey(this.pendingShare, threadId);
		this.errors = withoutKey(this.errors, threadId);
		const segment = this.threads.find((thread) => thread.id === threadId)?.anchor.entry_id;
		if (segment && this.voice.setShare(segment, value)) {
			this.showShare(threadId, value);
			return;
		}
		const existing = this.shareSaves[threadId];
		if (existing) {
			existing.wanted = value;
			this.showShare(threadId, value);
			return;
		}
		const confirmed = this.threads.find((known) => known.id === threadId)?.share_with_tutor ?? true;
		const { promise: settled, resolve } = Promise.withResolvers<void>();
		const save = { confirmed, wanted: value, settled };
		this.shareSaves = { ...this.shareSaves, [threadId]: save };
		this.showShare(threadId, value);
		try {
			while (save.wanted !== save.confirmed) {
				const target = save.wanted;
				try {
					await setSideChatShare(this.sessionId, threadId, target);
					if (this.lifetime.signal.aborted) return;
					save.confirmed = target;
				} catch (error) {
					if (this.lifetime.signal.aborted) return;
					if (save.wanted === target) {
						this.showShare(threadId, save.confirmed);
						if (segment) this.voice.setShare(segment, save.confirmed);
						this.fail(threadId, error);
						return;
					}
				}
			}
		} finally {
			this.shareSaves = withoutKey(this.shareSaves, threadId);
			resolve();
		}
	}

	private showShare(threadId: string, value: boolean): void {
		this.revision++;
		this.threads = this.threads.map((known) =>
			known.id === threadId ? { ...known, share_with_tutor: value } : known
		);
	}

	private adopt(thread: SideThread): void {
		this.revision++;
		this.threads = this.threads.some((known) => known.id === thread.id)
			? this.threads.map((known) => (known.id === thread.id ? thread : known))
			: [...this.threads, thread];
	}

	private attachViewed(): void {
		if (this.threadId && this.threadId in this.live) this.attach(this.threadId);
		else if (this.connection && this.connection.threadId !== this.threadId) {
			this.connection.controller.abort(ABORTED);
			this.connection = undefined;
		}
	}

	private attach(threadId: string): void {
		if (this.connection?.threadId === threadId) return;
		this.connection?.controller.abort(ABORTED);
		const connection = { threadId, controller: new AbortController() };
		this.connection = connection;
		void this.consume(connection);
	}

	/** Follows one answer's stream; after a dropped connection it waits, then reattaches. */
	private async consume(connection: Connection): Promise<void> {
		const { threadId, controller } = connection;
		let outages = 0;
		let terminal = false;
		try {
			while (!terminal && !controller.signal.aborted) {
				const run = new AbortController();
				const stopRun = () => run.abort(ABORTED);
				const stopOnResume = live.onResume(stopRun);
				controller.signal.addEventListener('abort', stopRun);
				try {
					await streamSideChat(
						this.sessionId,
						threadId,
						(event) => {
							if (this.connection !== connection) return;
							outages = 0;
							live.markDown(connection, false);
							terminal ||= event.type === 'done' || event.type === 'error';
							this.apply(threadId, event);
						},
						run.signal
					);
				} catch (error) {
					if (controller.signal.aborted || this.connection !== connection) return;
					if (!run.signal.aborted && !isNetworkFailure(error)) throw error;
				} finally {
					stopOnResume();
					controller.signal.removeEventListener('abort', stopRun);
				}
				if (terminal || run.signal.aborted) continue;
				live.markDown(connection, true);
				await live.wait(outages++, controller.signal);
			}
		} catch (error) {
			if (this.connection !== connection || controller.signal.aborted) return;
			this.live = withoutKey(this.live, threadId);
			this.fail(threadId, error);
			void this.refresh();
		} finally {
			live.markDown(connection, false);
		}
		if (this.connection === connection) this.connection = undefined;
	}

	private apply(threadId: string, event: SideStreamEvent): void {
		if (event.thread) {
			this.adopt(event.thread);
			this.uncertain = undefined;
		}
		if (event.type === 'text') {
			this.revision++;
			this.live = { ...this.live, [threadId]: event.text ?? '' };
		} else if (event.type === 'done') {
			this.live = withoutKey(this.live, threadId);
			this.errors = withoutKey(this.errors, threadId);
			scheduleCleanup();
		} else if (event.type === 'error') {
			this.live = withoutKey(this.live, threadId);
			this.errors = { ...this.errors, [threadId]: event.error ?? 'The side answer failed.' };
			void this.refresh();
		}
	}

	private fail(threadId: string, error: unknown): void {
		const message =
			error instanceof ApiError
				? (error.reason ?? error.message)
				: error instanceof Error
					? error.message
					: String(error);
		this.errors = { ...this.errors, [threadId]: message };
	}
}

function withoutKey<T>(record: Record<string, T>, key: string): Record<string, T> {
	return Object.fromEntries(Object.entries(record).filter(([name]) => name !== key));
}
