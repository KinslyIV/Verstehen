<script lang="ts" module>
	const loadCodePage = () => import('#lib/code/code-page.svelte');
</script>

<script lang="ts">
	import { flushSync, onMount, tick, untrack } from 'svelte';
	import { ArrowRight, ChevronUp, LoaderCircle } from '@lucide/svelte';
	import * as Scroller from '#lib/components/ui/message-scroller/index.js';
	import { ScrollView } from '#lib/components/ui/message-scroller/scroll-view.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import AssistantMessage from '#lib/markdown/assistant-message.svelte';
	import LearnerMessage from '#lib/markdown/learner-message.svelte';
	import { SessionController } from '#lib/session/controller.svelte.js';
	import type { PreloadedSession } from '#lib/session/preload.js';
	import { clientMode } from '#lib/api/connection.js';
	import OpenOnLaptop from '#lib/code/open-on-laptop.svelte';
	import LazyView from '#lib/layout/lazy-view.svelte';
	import { isTerminalFocused } from '#lib/code/focus.js';
	import DeferredRow from '#lib/session/deferred-row.svelte';
	import { FIRST_ROWS, TranscriptFill } from '#lib/session/transcript-fill.svelte.js';
	import {
		LOAD_ROWS,
		actionIndexes,
		shownStart,
		windowStart
	} from '#lib/session/transcript-window.js';
	import {
		OPENING_FAILURE,
		awaitsOpening,
		clearOpeningDraft,
		clearOpeningNotice,
		readOpening,
		stashOpening
	} from '#lib/session/opening.js';
	import QuestionDock from '#lib/questions/question-dock.svelte';
	import AnsweredCard from '#lib/questions/answered-card.svelte';
	import MalformedQuestion from '#lib/questions/malformed-question.svelte';
	import AbortTurnDialog from '#lib/questions/abort-turn-dialog.svelte';
	import { answeredQuestions } from '#lib/questions/answer-presentation.js';
	import { escAbortTarget, hasOpenOverlay, isInert } from '#lib/questions/keyboard.js';
	import { forwardDockWheel } from '#lib/session/dock-wheel.js';
	import { onAndroidBack } from '#lib/session/android-back.js';
	import TurnMinimap from '#lib/session/turn-minimap.svelte';
	import { turnTicks } from '#lib/session/turn-minimap.js';
	import { compactionDividers, cutDividerText } from '#lib/session/compaction.js';
	import { workingStatus } from '#lib/session/working-status.js';
	import { copyableAssistantText, formatMessageTime } from '#lib/session/message-meta.js';
	import { layout } from '#lib/layout/tiers.svelte.js';
	import { adaptiveQuestionLayout } from '#lib/layout/adaptive-question-layout.svelte.js';
	import { WIDE_DOCK_REM } from '#lib/questions/question-layout.svelte.js';
	import { cn } from '#lib/utils.js';
	import MessageCopyButton from './message-copy-button.svelte';
	import PhaseDivider from '#lib/teaching/phase-divider.svelte';
	import { failureShownAtDispatch } from '#lib/jobs/jobs.js';
	import DispatchCard from '#lib/jobs/dispatch-card.svelte';
	import MarkerCard from '#lib/jobs/marker-card.svelte';
	import ImageCard from '#lib/teaching/image-card.svelte';
	import SideEntryButton from '#lib/sidechat/side-entry-button.svelte';
	import SessionPhaseMeta from '#lib/session/session-phase-meta.svelte';
	import LessonSelection from '#lib/sidechat/lesson-selection.svelte';
	import PracticeDock from '#lib/practice/practice-dock.svelte';
	import PracticeProgressStrip from '#lib/practice/practice-progress-strip.svelte';
	import PracticeSummaryCard from '#lib/practice/practice-summary-card.svelte';
	import {
		modelSolutionForConclude,
		problemInputForConclude,
		thinkingActionOf,
		type ActiveProblem
	} from '#lib/practice/state.js';
	import ProblemCard from '#lib/practice/problem-card.svelte';
	import ThinkingCard from '#lib/practice/thinking-card.svelte';
	import ConcludeCard from '#lib/practice/conclude-card.svelte';
	import GraphContextCard from '#lib/graph/graph-context-card.svelte';
	import { graphContextOf } from '#lib/graph/graph-context.js';
	import { asObject } from '#lib/questions/question-input.js';
	import ProbeAssessment from '#lib/teaching/probe-assessment.svelte';
	import PrepareSessionCard from '#lib/chat/prepare-session-card.svelte';
	import GraphProposalCard from '#lib/chat/graph-proposal-card.svelte';
	import SettingsProposalCard from '#lib/chat/settings-proposal-card.svelte';
	import SyllabusProposalCard from '#lib/chat/syllabus-proposal-card.svelte';
	import { proposalOutcomes } from '#lib/chat/settings-proposal.js';
	import ToolCallCard from '#lib/teaching/tool-call-card.svelte';
	import PlanDiagram from '#lib/teaching/plan-diagram.svelte';
	import { planSnapshot } from '#lib/teaching/plan.js';
	import { getPlanPanel } from '#lib/teaching/plan-panel.js';
	import {
		flashJumpTarget,
		teachingStepElement,
		type TeachingStep
	} from '#lib/teaching/plan-navigation.js';
	import { responseResults } from '#lib/teaching/delivery.js';
	import { responseProse, type ResponseItem } from '#lib/teaching/response-prose.js';
	import { questionNeedsReveal, revealArrival } from '#lib/questions/question-input.js';
	import type { PendingQuestion } from '#lib/questions/pending.js';
	import type { Entry, Reference, SessionDetail, UserImage } from '#lib/api/client.js';
	import Revertible from '#lib/session/revertible.svelte';
	import RevertDialog from '#lib/session/revert-dialog.svelte';
	import Composer from './composer.svelte';
	import StatsBar from './stats-bar.svelte';
	import ModelControls from './model-controls.svelte';
	import SetupDialog from './setup-dialog.svelte';
	import Reasoning from './reasoning.svelte';
	import RenameSession from './rename-session.svelte';
	import { holdCleanup, scheduleCleanup } from '#lib/layout/idle-cleanup.js';
	/** `problem` is the id of a teacher message that posed a problem: the thread opens scrolled to it. */
	let {
		id,
		problem,
		initial
	}: { id: string; problem?: string; initial?: SessionDetail | PreloadedSession } = $props();
	const savedReferences = (details: unknown) =>
		asObject(details)?.references as Reference[] | undefined;
	const savedImages = (details: unknown) => asObject(details)?.images as UserImage[] | undefined;
	const controller = untrack(() => new SessionController(id, initial));
	const panel = getPlanPanel();
	controller.onNewPlan = panel?.open;
	const phases = $derived(controller.phases);
	const phase = $derived(controller.phase);
	const { results, dispatches } = $derived(responseResults(controller.entries));
	const latestAssistantId = $derived.by(() => {
		for (let i = controller.entries.length - 1; i >= 0; i--) {
			const entry = controller.entries[i]!;
			if (entry.kind !== 'assistant') continue;
			const hasThinking = entry.parts.some(
				(part) => part.type === 'thinking' && part.thinking.trim().length > 0
			);
			const prose = responseProse(
				entry,
				results.get(entry.entry_id!),
				entry.entry_id === controller.streamingEntryId
			);
			if (hasThinking || prose.length) return entry.entry_id;
		}
		return undefined;
	});
	const activeStatus = $derived(
		controller.compacting
			? null
			: workingStatus(
					controller.entries,
					results,
					controller.streamingEntryId,
					controller.busy,
					controller.completedToolCallIds
				)
	);
	let elapsedSec = $state(0);
	$effect(() => {
		if (!controller.busy) {
			elapsedSec = 0;
			return;
		}
		const started = Date.now();
		elapsedSec = 0;
		const timer = setInterval(() => {
			elapsedSec = Math.floor((Date.now() - started) / 1000);
		}, 1000);
		return () => clearInterval(timer);
	});
	const cards = $derived(answeredQuestions(controller.record?.entries ?? []));
	const ticks = $derived(turnTicks(controller.entries, cards, results));
	const tickIds = $derived(new Set(ticks.map(({ id }) => id)));
	const pending = $derived(controller.pendingQuestion);
	const dividers = $derived(compactionDividers(controller.entries));
	const outcomes = $derived(proposalOutcomes(controller.entries));
	const jobsByCall = $derived(new Map(controller.jobs.jobs.map((job) => [job.tool_call_id, job])));
	type Assistant = Extract<Entry, { kind: 'assistant' }>;
	const thinkingOf = (entry: Assistant) =>
		entry.parts
			.filter((part) => part.type === 'thinking')
			.map((part) => part.thinking)
			.filter((text) => text.trim().length > 0)
			.join('\n\n');
	const proseOf = (entry: Assistant) =>
		responseProse(
			entry,
			results.get(entry.entry_id!),
			entry.entry_id === controller.streamingEntryId
		);
	const malformedOf = (entry: Assistant) =>
		controller.busy
			? []
			: controller.questionCalls.filter(
					(call) => call.messageId === entry.entry_id && !call.question
				);
	const segmentOf = (entry: Assistant) =>
		controller.record?.side_segments.entry_points[entry.entry_id!];

	/** Which row a marker draws, if any. */
	function markerRow(entry: Extract<Entry, { kind: 'marker' }>) {
		if (graphContextOf(entry)) return 'graph';
		if (entry.marker_type === 'subagent-steer' || entry.marker_type === 'subagent-abort')
			return failureShownAtDispatch(entry, jobsByCall, dispatches) ? undefined : 'job';
		if (!entry.display) return;
		if (entry.marker_type === 'practice-thinking') return 'thinking';
		if (entry.marker_type === 'practice-next') return 'next';
		if (entry.marker_type === 'practice-wrap-up') return 'wrap-up';
		if (entry.marker_type === 'problem-dismissed') return 'dismissed';
		if (entry.marker_type === 'probe-handoff')
			return controller.isPractice || controller.isChat ? undefined : 'handoff';
		if (planSnapshot(entry)) return 'plan';
	}

	/** Whether the transcript draws a row for `entry`, dividers aside. */
	function hasRow(entry: Entry): boolean {
		if (entry.kind === 'user') return true;
		if (entry.kind === 'assistant')
			return !!(
				thinkingOf(entry) ||
				proseOf(entry).length ||
				malformedOf(entry).length ||
				segmentOf(entry)
			);
		if (entry.kind === 'marker' && markerRow(entry)) return true;
		return cards.has(entry.entry_id!);
	}

	let loadedId = $state<string>();
	/** Last shown start, kept so that deciding or appending never takes shown rows away. */
	let keptId: string | undefined;
	let loadedNotice = $state('');
	const actionEntryIds = $derived(
		new Set([
			problem,
			controller.activeProblem?.entryId,
			...controller.questionCalls.map((call) => call.messageId)
		])
	);
	/** Older entries are left out until asked for; the index of the first one shown. */
	const shownFrom = $derived.by(() => {
		const actions = actionIndexes(controller.entries, actionEntryIds, outcomes);
		return shownStart(controller.entries, hasRow, actions, [loadedId, keptId]);
	});
	$effect.pre(() => {
		keptId = controller.entries[shownFrom]?.entry_id;
	});
	/** Effects follow this: every streamed update replaces `entries`, mostly at the same length. */
	const rowCount = $derived(controller.entries.length - shownFrom);
	const scrollView = new ScrollView();
	const fill = new TranscriptFill(
		{ entries: () => controller.entries, from: () => shownFrom, viewport: () => viewport },
		scrollView
	);
	let viewport = $state<HTMLDivElement | null>(null);
	let lesson = $state<HTMLElement | null>(null);
	let dockBlock = $state<HTMLDivElement | null>(null);
	let expanded = $state(true);
	let collapsedFor = $state<string>();
	let revealedKey = $state<string>();
	let abortTarget = $state<'turn' | PendingQuestion | ActiveProblem>();
	/** The learner action waiting for its revert confirmation. */
	let revertId = $state<string>();
	// The scroll guard owns bottom pinning during background layout.
	let measuring = $state(false);
	const followBottom = $derived(
		controller.isPractice ||
			controller.isChat ||
			controller.questionCalls.length > 0 ||
			cards.size > 0 ||
			phase !== 'probe'
	);
	const autoScroll = $derived((controller.busy || (!fill.filling && !measuring)) && followBottom);
	let previousHeight = 0;
	let previousContentHeight = 0;
	let dockHeight = $state(0);
	let reserve = $state(0);
	let reservedFor: string | undefined;
	let pinAfterReserve = false;
	let folderNotice = $state<string | null>(null);
	const dockOwner = $derived(pending?.key ?? controller.activeProblem?.toolCallId);
	const manuallyCollapsed = $derived(dockOwner !== undefined && collapsedFor === dockOwner);
	const dockExpanded = $derived(expanded && !manuallyCollapsed);
	const pendingNeedsReveal = $derived(
		pending
			? questionNeedsReveal(pending.question.tool, { type: pending.question.questionType }, phase)
			: false
	);
	const pendingRevealed = $derived(
		!pending ||
			!pendingNeedsReveal ||
			revealArrival(controller.questionArrival.wasQuestion).revealed ||
			revealedKey === pending.key
	);
	const dockCardOpen = $derived(
		dockExpanded && ((!!pending && pendingRevealed) || (!pending && !!controller.activeProblem))
	);
	let columnHeight = $state(0);
	let wideDock = $state(false);
	/** The question card may widen and split into columns; never on the phone. */
	const adaptiveDock = $derived(adaptiveQuestionLayout.enabled && layout.tier !== 'phone');

	/** The transcript column's height: the dock's height budget. */
	$effect(() => {
		const column = viewport;
		if (!column) return;
		const sync = () => {
			columnHeight = column.clientHeight;
		};
		sync();
		const observer = new ResizeObserver(sync);
		observer.observe(column);
		return () => observer.disconnect();
	});

	/** The transcript's bottom reserve: the dock's tallest height while one question or problem owns it. */
	$effect.pre(() => {
		const height = dockHeight;
		const owner = dockOwner;
		untrack(() => {
			const next = owner && owner === reservedFor ? Math.max(reserve, height) : height;
			if (
				next !== reserve &&
				viewport &&
				followBottom &&
				!autoScroll &&
				scrollView.atBottom(viewport)
			) {
				pinAfterReserve = true;
			}
			reserve = next;
			reservedFor = owner;
		});
	});

	$effect(() => {
		void reserve;
		if (!pinAfterReserve) return;
		pinAfterReserve = false;
		if (viewport) scrollView.pinToBottom(viewport);
	});

	$effect(() => {
		if (fill.filling && viewport) return fill.run();
	});

	/** A turn's end, the opening and newly loaded rows each leave garbage for the next pause. */
	$effect(() => {
		void shownFrom;
		if (!controller.busy && !fill.filling) scheduleCleanup();
	});

	/** A cleanup asked for earlier must not land in a reply, also before its first text. */
	$effect(() => {
		if (controller.busy || controller.side.answering) return holdCleanup();
	});

	/** Once every row has content, rows are measured in idle time so the scrollbar knows real heights. */
	$effect(() => {
		if (fill.filling || !viewport) return;
		void rowCount;
		measuring = true;
		return Scroller.measureRows(viewport, scrollView, () => {
			measuring = false;
		});
	});

	function handleScroll() {
		if (!viewport) return;
		const corrected = scrollView.noteScroll(viewport);
		const resized =
			previousHeight !== viewport.clientHeight || previousContentHeight !== viewport.scrollHeight;
		previousHeight = viewport.clientHeight;
		previousContentHeight = viewport.scrollHeight;
		if (resized || corrected) return;
		const distance = viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop;
		if (distance > 96) expanded = false;
		if (distance < 16) expanded = true;
	}

	function handleWheel(event: WheelEvent) {
		if (event.deltaY !== 0) scrollView.noteScrollIntent();
		if (
			!dockExpanded &&
			event.deltaY > 0 &&
			viewport &&
			viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 16
		) {
			void expand();
		}
	}

	async function collapse() {
		if (!dockOwner) return;
		const openHeight = dockBlock?.offsetHeight ?? dockHeight;
		collapsedFor = dockOwner;
		await tick();
		const closedHeight = dockBlock?.offsetHeight ?? 0;
		if (viewport && openHeight > closedHeight) {
			viewport.scrollTop = Math.max(0, viewport.scrollTop - (openHeight - closedHeight));
		}
	}

	async function expand() {
		collapsedFor = undefined;
		if (pending) revealedKey = pending.key;
		expanded = true;
		await tick();
		viewport?.scrollTo({ top: viewport.scrollHeight });
	}

	function openSide(segmentId: string, quote?: string) {
		controller.side.open(segmentId, quote);
		panel?.open('side-chat');
	}

	function escape(event: KeyboardEvent) {
		if (
			event.key !== 'Escape' ||
			event.defaultPrevented ||
			event.isComposing ||
			event.repeat ||
			controller.isCode ||
			isInert(lesson) ||
			isTerminalFocused(event.target)
		)
			return;
		if (requestAbort()) event.preventDefault();
	}

	/** Escape and Android Back: ask to abort the pending question, problem, or turn; false if none. */
	function requestAbort(): boolean {
		const target = escAbortTarget({
			overlay:
				!!abortTarget ||
				!!revertId ||
				controller.setupOpen ||
				controller.modelMenuOpen ||
				hasOpenOverlay(),
			pending: !!pending,
			problem: !!controller.activeProblem,
			busy: controller.busy
		});
		if (!target) return false;
		abortTarget =
			target === 'question' ? pending : target === 'problem' ? controller.activeProblem : target;
		return true;
	}

	/** Android Back folds an open dock first so the learner can read the lesson, then asks to abort. */
	function handleAndroidBack(): boolean {
		if (controller.isCode || isInert(lesson)) return false;
		if (
			dockCardOpen &&
			!abortTarget &&
			!controller.setupOpen &&
			!controller.modelMenuOpen &&
			!hasOpenOverlay()
		) {
			void collapse();
			return true;
		}
		return requestAbort();
	}

	function confirmAbort() {
		const target = abortTarget;
		abortTarget = undefined;
		if (target === 'turn') void controller.stop();
		else if (target && 'key' in target) {
			collapsedFor = undefined;
			revealedKey = undefined;
			void controller.dismissPending(target);
		} else if (target) {
			collapsedFor = undefined;
			void controller.dismissProblem(target);
		}
	}

	const problemEntry = $derived(
		controller.entries.find((entry) => problem && entry.entry_id === problem)?.entry_id
	);
	/** A linked problem is a jump made at opening; its card then scrolls itself into the middle. */
	$effect(() => {
		const id = problemEntry;
		if (!id || !viewport) return;
		const above = viewport.clientHeight / 2;
		queueMicrotask(() => prepareJump(id, above));
	});

	/** Ends following the reply, as a scroll by the learner does, before rows are added or left. */
	function releaseFollow() {
		viewport?.dispatchEvent(new WheelEvent('wheel'));
	}

	function show(start: number) {
		loadedId = controller.entries[start]?.entry_id;
		flushSync();
	}

	function loadPrevious() {
		loadedNotice = '';
		releaseFollow();
		const start = windowStart(controller.entries, hasRow, shownFrom, LOAD_ROWS);
		fill.addAbove(shownFrom, () => show(start));
		if (shownFrom === 0) viewport?.focus({ preventScroll: true });
		requestAnimationFrame(() => (loadedNotice = 'Previous messages loaded'));
	}

	/** Loads and fills where a jump to entry `id` lands; false when that was already there. */
	function prepareJump(id: string, above = 0): boolean {
		const index = controller.entries.findIndex((entry) => entry.entry_id === id);
		if (index < 0 || (index >= shownFrom && !fill.isWaiting(index))) return false;
		releaseFollow();
		if (index < shownFrom) show(windowStart(controller.entries, hasRow, index + 1, 1));
		fill.around(index, above);
		return true;
	}

	/** Scrolls a teaching step into view and flashes it. */
	async function jumpToStep(step: TeachingStep) {
		await tick();
		prepareJump(step.entryId);
		const target = viewport && teachingStepElement(viewport, step);
		if (!target) return;
		releaseFollow();
		target.scrollIntoView({ block: 'start' });
		flashJumpTarget(target);
	}

	onMount(() => {
		const unwatchPlan = panel?.watch(controller, jumpToStep);
		void (async () => {
			await controller.load();
			if (controller.isCode) return;
			void controller.jobs.refresh();
			void controller.jobs.refreshExtractions();
			void controller.side.refresh();
			const opening = readOpening(id);
			if (opening?.notice) folderNotice = opening.notice;
			if (opening && controller.record && awaitsOpening(controller.entries) && !controller.busy) {
				if (!opening.attempted) {
					controller.draft = opening.text;
					controller.images.replaceWith(opening.images ?? []);
					try {
						stashOpening(id, opening.text, true, opening.notice, opening.images);
						await controller.send();
					} catch {
						controller.error = OPENING_FAILURE;
					} finally {
						clearOpeningDraft(id);
					}
				} else if (opening.text || opening.images?.length) {
					if (
						!controller.draft.trim() &&
						controller.pendingReferences.length === 0 &&
						controller.images.items.length === 0
					) {
						controller.draft = opening.text;
						controller.images.replaceWith(opening.images ?? []);
					}
					clearOpeningDraft(id);
				}
			}
		})();
		const sync = (event: Event) => {
			const detail = (event as CustomEvent<string>).detail;
			if (detail === id || detail === '') void controller.synchronize();
		};
		const syncSideChats = (event: Event) => {
			if (controller.isCode) return;
			const detail = (event as CustomEvent<string>).detail;
			if (detail === id || detail === '') void controller.side.refresh();
		};
		const syncJobs = (event: Event) => {
			if (controller.isCode) return;
			const detail = (event as CustomEvent<string>).detail;
			if (detail === id || detail === '') controller.jobs.schedule();
		};
		window.addEventListener('verstehen:sessions-changed', sync);
		window.addEventListener('verstehen:jobs-changed', syncJobs);
		const syncExtractions = () => {
			if (controller.isCode) return;
			controller.scheduleCoverage();
			void controller.jobs.refreshExtractions();
		};
		const syncCoverage = () => {
			if (controller.isCode) return;
			controller.scheduleCoverage();
		};
		window.addEventListener('verstehen:side-chats-changed', syncSideChats);
		window.addEventListener('verstehen:extractions-changed', syncExtractions);
		window.addEventListener('verstehen:graph-changed', syncCoverage);
		const stopAndroidBack = onAndroidBack(handleAndroidBack);
		const stopJobFocus = controller.watchJobFocus();
		return () => {
			stopAndroidBack();
			stopJobFocus();
			window.removeEventListener('verstehen:sessions-changed', sync);
			window.removeEventListener('verstehen:jobs-changed', syncJobs);
			window.removeEventListener('verstehen:side-chats-changed', syncSideChats);
			window.removeEventListener('verstehen:extractions-changed', syncExtractions);
			window.removeEventListener('verstehen:graph-changed', syncCoverage);
			unwatchPlan?.();
			controller.dispose();
		};
	});
</script>

<svelte:window onkeydown={escape} />

{#if controller.isCode && clientMode() === 'remote'}
	<OpenOnLaptop />
{:else if controller.isCode}
	<LazyView load={loadCodePage}>
		{#snippet children(CodePage)}
			<CodePage {controller} />
		{/snippet}
	</LazyView>
{:else}
	<section
		bind:this={lesson}
		class="relative flex h-full min-h-0 min-w-0 flex-col"
		aria-label="Lesson"
		style:--dock-reserve="{reserve}px"
		style:--dock-height="{dockHeight}px"
	>
		{#if controller.record && (!panel || layout.tier === 'phone')}<div
				class={cn(
					'mx-auto flex w-full max-w-(--verstehen-transcript-max) shrink-0 items-center gap-3 px-6 max-md:px-4',
					panel ? 'py-1.5' : 'py-3'
				)}
			>
				{#if !panel}<RenameSession
						{id}
						title={controller.record.title}
						onrenamed={(title) => {
							controller.patchRecord({ title });
						}}
					/>{/if}
				<SessionPhaseMeta {controller} />
			</div>{/if}
		{#if controller.isPractice && controller.record}
			<PracticeProgressStrip
				ledger={controller.practiceLedger}
				hasActiveProblem={!!controller.activeProblem}
				busy={controller.busy}
				compacting={controller.compacting}
				onwrapup={() => void controller.sendWrapUp()}
			/>
		{/if}
		<Scroller.Provider {autoScroll}>
			<Scroller.Root>
				<Scroller.Viewport
					bind:ref={viewport}
					onscroll={handleScroll}
					onwheel={handleWheel}
					ontouchmove={() => scrollView.noteScrollIntent()}
					aria-label="Conversation"
				>
					<Scroller.Content
						class="mx-auto w-full max-w-(--verstehen-transcript-max) gap-6 px-6 pt-6 pb-[calc(var(--dock-reserve)+1.5rem)] max-md:px-4"
					>
						{#if shownFrom > 0}<Button
								variant="ghost"
								size="sm"
								data-testid="load-previous"
								class="self-center text-muted-foreground"
								onclick={loadPrevious}
							>
								<ChevronUp aria-hidden="true" />
								Load previous messages
							</Button>{/if}
						{#each controller.entries.slice(shownFrom) as entry, offset (entry.entry_id)}
							{@const index = shownFrom + offset}
							{@const card = cards.get(entry.entry_id!)}
							{@const marker = entry.kind === 'marker' ? markerRow(entry) : undefined}
							<DeferredRow
								entryId={entry.entry_id}
								deferred={fill.isWaiting(index)}
								quiet={fill.isOlder(index)}
								eager={offset >= rowCount - FIRST_ROWS}
							>
								{#if dividers.cutBefore && entry.entry_id === dividers.cutBefore.entryId}<Scroller.Item>
										<div
											role="separator"
											aria-label="History compacted"
											data-testid="compaction-cut-divider"
											class="flex items-center gap-3"
										>
											<span class="flex-1 border-t-2 border-dotted border-border" aria-hidden="true"
											></span>
											<span
												class="rounded-md border px-2.5 py-0.5 text-xs font-medium tracking-wide text-muted-foreground uppercase"
											>
												{cutDividerText(dividers.cutBefore.tokensBefore)}
											</span>
											<span class="flex-1 border-t-2 border-dotted border-border" aria-hidden="true"
											></span>
										</div>
									</Scroller.Item>{/if}
								{#if index === phases.teachAt && !controller.isPractice && !controller.isChat}<Scroller.Item>
										<PhaseDivider phase="teach" />
									</Scroller.Item>{/if}
								{#if entry.kind === 'user'}
									<Scroller.Item
										messageId={tickIds.has(entry.entry_id!) ? entry.entry_id : undefined}
									>
										<LearnerMessage
											content={entry.text}
											createdAt={entry.created_at}
											references={entry.references}
											images={entry.images}
											onrevert={() => (revertId = entry.entry_id)}
										/>
									</Scroller.Item>
								{:else if entry.kind === 'assistant'}
									{@const thinking = thinkingOf(entry)}
									{@const streaming = entry.entry_id === controller.streamingEntryId}
									{@const prose = proseOf(entry)}
									{@const malformed = malformedOf(entry)}
									{@const segmentId = segmentOf(entry)}
									{@const copyText = copyableAssistantText(prose)}
									{@const time = formatMessageTime(entry.created_at)}
									{#if thinking || prose.length || malformed.length}
										{@const problemAt = prose.findIndex((item) => item.kind === 'problem')}
										{@const split = problemAt > 0 || (problemAt === 0 && !!thinking)}
										{#if split}<Scroller.Item>
												{#if thinking}<Reasoning text={thinking} {streaming} />{/if}
												{@render responseItems(entry.entry_id!, prose, 0, problemAt, streaming)}
											</Scroller.Item>{/if}
										<Scroller.Item
											class="group/row"
											messageId={tickIds.has(entry.entry_id!) || problem === entry.entry_id
												? entry.entry_id
												: undefined}
										>
											{#if thinking && !split}<Reasoning text={thinking} {streaming} />{/if}
											{@render responseItems(
												entry.entry_id!,
												prose,
												split ? problemAt : 0,
												prose.length,
												streaming
											)}
											{#each malformed as call (call.key)}
												<MalformedQuestion
													blocked={controller.questionCalls.some(
														({ question }) => question !== undefined
													) || controller.compacting}
													onretry={() => void controller.retryQuestion(call)}
												/>
											{/each}
											{#if !streaming && (copyText || time || segmentId)}
												<div
													data-testid="message-footer"
													class={cn(
														'mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground transition-opacity',
														entry.entry_id === latestAssistantId ||
															(segmentId && controller.side.hasHistory(segmentId))
															? 'opacity-100'
															: 'opacity-40 group-focus-within/row:opacity-100 group-hover/row:opacity-100 coarse:opacity-100'
													)}
												>
													{#if copyText}<MessageCopyButton text={copyText} />{/if}
													{#if time}
														<time
															data-testid="message-time"
															datetime={entry.created_at}
															title={time.full}
															class="px-1 text-muted-foreground/70 tabular-nums"
														>
															{time.short}
														</time>
													{/if}
													{#if segmentId}
														<div class="ml-auto">
															<SideEntryButton
																{segmentId}
																hasHistory={controller.side.hasHistory(segmentId)}
																onopen={openSide}
															/>
														</div>
													{/if}
												</div>
											{/if}
										</Scroller.Item>
									{:else if segmentId}
										<Scroller.Item>
											<div class="flex justify-end">
												<SideEntryButton
													{segmentId}
													hasHistory={controller.side.hasHistory(segmentId)}
													onopen={openSide}
												/>
											</div>
										</Scroller.Item>
									{/if}
								{:else if marker === 'graph'}
									<Scroller.Item>
										<GraphContextCard selection={graphContextOf(entry)!} />
									</Scroller.Item>
								{:else if entry.kind === 'marker' && marker === 'thinking'}
									{@const text = asObject(entry.details)?.text}
									<Scroller.Item>
										<Revertible action="this work" onrevert={() => (revertId = entry.entry_id)}>
											<ThinkingCard
												text={typeof text === 'string' ? text : entry.content}
												action={thinkingActionOf(entry.details)}
												references={savedReferences(entry.details)}
												images={savedImages(entry.details)}
											/>
										</Revertible>
									</Scroller.Item>
								{:else if marker === 'next'}
									<Scroller.Item>
										<Revertible action="Next problem" onrevert={() => (revertId = entry.entry_id)}>
											<p
												data-testid="practice-next-line"
												class="flex items-center justify-center gap-1.5 py-1 text-xs font-medium tracking-wide text-muted-foreground uppercase"
											>
												<ArrowRight class="size-3" aria-hidden="true" /> Next problem
											</p>
										</Revertible>
									</Scroller.Item>
								{:else if marker === 'wrap-up'}
									<Scroller.Item>
										<Revertible action="Wrap up" onrevert={() => (revertId = entry.entry_id)}>
											<p
												data-testid="practice-wrap-up-line"
												class="py-1 text-center text-xs font-medium tracking-wide text-muted-foreground uppercase"
											>
												Wrap up
											</p>
										</Revertible>
									</Scroller.Item>
								{:else if marker === 'dismissed'}
									<Scroller.Item>
										<Revertible
											action="discarding this problem"
											onrevert={() => (revertId = entry.entry_id)}
										>
											<p
												data-testid="problem-dismissed-line"
												class="py-1 text-center text-xs font-medium tracking-wide text-muted-foreground uppercase"
											>
												Problem discarded
											</p>
										</Revertible>
									</Scroller.Item>
								{:else if marker === 'handoff'}
									<Scroller.Item><PhaseDivider phase="plan" /></Scroller.Item>
								{:else if marker === 'plan'}
									<Scroller.Item>
										<button
											type="button"
											aria-label="Open the full plan"
											data-testid="plan-block"
											class="block w-full rounded-lg p-1 focus-visible:outline-ring"
											onclick={() => panel?.open()}
										>
											<PlanDiagram plan={planSnapshot(entry)!} />
										</button>
									</Scroller.Item>
								{:else if entry.kind === 'marker' && marker === 'job'}
									<Scroller.Item>
										<MarkerCard
											{entry}
											inverted={controller.record?.artifact_views?.[entry.entry_id!] ?? false}
											oninvert={(value) => controller.setInverted(entry.entry_id!, value)}
											onsenderror={(text) => controller.sendDemoError(text)}
											lesson={controller.lessonDemos}
										/>
									</Scroller.Item>
								{:else if card}
									<Scroller.Item
										messageId={tickIds.has(entry.entry_id!) ? entry.entry_id : undefined}
									>
										<Revertible action="this answer" onrevert={() => (revertId = entry.entry_id)}>
											<AnsweredCard {...card} cacheId={entry.entry_id} />
										</Revertible>
									</Scroller.Item>
								{/if}
								{#each Array(dividers.momentsAfter.get(entry.entry_id!) ?? 0).keys() as moment (moment)}
									<Scroller.Item>
										<p
											data-testid="compaction-moment"
											class="py-1 text-center text-xs text-muted-foreground/70"
										>
											Context compacted
										</p>
									</Scroller.Item>
								{/each}
							</DeferredRow>
						{/each}
						{#if controller.compacting}<p
								data-testid="compacting-indicator"
								class="flex shimmer items-center gap-2 text-sm text-muted-foreground"
							>
								<LoaderCircle class="size-3 animate-spin" aria-hidden="true" />
								Compacting context…
							</p>{:else if activeStatus}<p
								data-testid="working-indicator"
								class="flex items-center gap-2 text-sm text-muted-foreground"
							>
								<LoaderCircle class="size-3.5 shrink-0 animate-spin" aria-hidden="true" />
								<span role="status" class="shimmer">{activeStatus}</span>
								{#if elapsedSec >= 2}
									<span
										data-testid="working-elapsed"
										class="text-xs text-muted-foreground/70 tabular-nums"
									>
										· {elapsedSec}s
									</span>
								{/if}
							</p>{/if}
					</Scroller.Content>
				</Scroller.Viewport>
				<TurnMinimap
					{ticks}
					reveal={(id) => {
						if (prepareJump(id)) return 'auto';
						scrollView.noteScrollIntent();
						return 'smooth';
					}}
				/>
				<Scroller.Button
					aria-label="Scroll to bottom"
					onclick={() => scrollView.noteScrollIntent()}
					variant="outline"
					size="icon"
					class={cn(
						'rounded-full bg-card shadow-lg ring-1 ring-foreground/10 data-[direction=end]:bottom-[calc(var(--dock-height)+2.5rem)] dark:bg-card',
						controller.isPractice &&
							'max-md:inset-s-auto max-md:inset-e-3 max-md:translate-x-0 max-md:rtl:translate-x-0'
					)}
				/>
			</Scroller.Root>
		</Scroller.Provider>
		<p aria-live="polite" class="sr-only">{loadedNotice}</p>
		{#snippet responseItems(
			entryId: string,
			items: ResponseItem[],
			from: number,
			to: number,
			streaming: boolean
		)}
			{#each items.slice(from, to) as item, i (from + i)}
				{#if item.kind === 'text'}
					<div data-source-entry-id={entryId} data-prose-part={item.part}>
						<AssistantMessage
							content={item.text}
							streaming={streaming && from + i === items.length - 1}
						/>
					</div>
				{:else if item.kind === 'image'}
					<ImageCard result={item.result} />
				{:else if item.kind === 'job'}
					<DispatchCard
						kind={item.jobKind}
						job={jobsByCall.get(item.toolCallId)}
						now={controller.jobs.now}
					/>
				{:else if item.kind === 'problem'}
					<ProblemCard statement={item.statement} {entryId} focused={problem === entryId} />
				{:else if item.kind === 'conclude'}
					<ConcludeCard
						args={item.args}
						problemInput={problemInputForConclude(controller.entries, item.toolCallId)}
						reveal={modelSolutionForConclude(controller.entries, item.toolCallId)}
					/>
				{:else if item.kind === 'practice-summary'}
					<PracticeSummaryCard
						args={item.args}
						toolCallId={item.toolCallId}
						sessionId={id}
						sessionTitle={controller.record?.title}
						folderId={controller.record?.folder_id}
						graphMeta={controller.practiceGraphMeta}
					/>
				{:else if item.kind === 'probe'}
					<ProbeAssessment args={item.args} result={item.result} />
				{:else if item.kind === 'prepared-session'}
					<PrepareSessionCard result={item.result} sessionId={id} />
				{:else if item.kind === 'graph-proposal'}
					<GraphProposalCard
						result={item.result}
						sessionId={id}
						saved={outcomes.get(item.result.tool_call_id)}
					/>
				{:else if item.kind === 'settings-proposal'}
					<SettingsProposalCard
						result={item.result}
						sessionId={id}
						saved={outcomes.get(item.result.tool_call_id)}
					/>
				{:else if item.kind === 'syllabus-proposal'}
					<SyllabusProposalCard
						result={item.result}
						sessionId={id}
						saved={outcomes.get(item.result.tool_call_id)}
					/>
				{:else if item.kind === 'syllabus-done'}
					<p
						data-testid="syllabus-block-done-chip"
						class="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-700 dark:text-emerald-300"
					>
						Marked syllabus block done
					</p>
				{:else if item.kind === 'tool'}
					<ToolCallCard
						name={item.name}
						args={item.args}
						result={item.result}
						stopped={item.stopped}
						sessionId={id}
						toolCallId={item.toolCallId}
					/>
				{:else}
					<p data-testid="tool-retry" class="py-1 text-center text-xs text-muted-foreground">
						Retrying…
					</p>
				{/if}
			{/each}
		{/snippet}
		{#snippet models()}<ModelControls
				sessionId={id}
				kind={controller.record?.kind}
				pick={controller.modelPick}
				onpick={(pick) => controller.choosePick(pick)}
				bind:open={controller.modelMenuOpen}
				notice={controller.notice}
			/>{/snippet}
		<div class="pointer-events-none absolute inset-x-0 bottom-0 z-20">
			<div
				bind:this={dockBlock}
				bind:clientHeight={dockHeight}
				{@attach forwardDockWheel(() => viewport)}
				class="pointer-events-none relative"
				style:--verstehen-dock-max={wideDock
					? `min(${WIDE_DOCK_REM}rem, var(--verstehen-transcript-max, 100%))`
					: undefined}
			>
				{#if folderNotice}<div
						role="status"
						data-testid="session-folder-notice"
						class="mx-auto w-full max-w-[var(--verstehen-dock-max,48rem)] px-6 pb-2 max-md:px-4"
					>
						<div
							class="pointer-events-auto flex items-center justify-between gap-3 rounded-lg border bg-card/95 px-3 py-1.5 text-xs text-muted-foreground shadow-sm backdrop-blur-sm"
						>
							<span>{folderNotice}</span>
							<Button
								variant="ghost"
								size="xs"
								onclick={() => {
									folderNotice = null;
									clearOpeningNotice(id);
								}}
							>
								Dismiss
							</Button>
						</div>
					</div>{/if}
				{#if controller.error}<div
						role="alert"
						class="mx-auto w-full max-w-[var(--verstehen-dock-max,48rem)] px-6 pb-2 max-md:px-4"
					>
						<div
							class="pointer-events-auto flex items-center gap-3 rounded-lg border border-destructive/30 bg-card/95 px-3 py-1.5 text-sm text-destructive shadow-sm backdrop-blur-sm"
						>
							<span>{controller.error}</span>{#if !pending && !controller.retryBlocked}<Button
									variant="outline"
									size="sm"
									disabled={controller.busy || controller.compacting}
									onclick={() => void controller.send('retry')}
								>
									Retry
								</Button>{/if}
						</div>
					</div>{/if}
				{#if pending}
					{#key pending.key}
						<QuestionDock
							question={pending.question}
							entryId={pending.messageId}
							initialDraft={controller.getQuestionDraft(pending.key)}
							teach={phase === 'teach'}
							requiresReveal={pendingNeedsReveal}
							wasQuestion={controller.questionArrival.wasQuestion}
							expanded={dockExpanded}
							busy={controller.busy}
							compacting={controller.compacting}
							modelMenuOpen={controller.modelMenuOpen}
							onexpand={() => void expand()}
							oncollapse={() => void collapse()}
							onsubmit={(answer, draft) => {
								revealedKey = undefined;
								if (pending) void controller.answerQuestion(pending, answer, draft);
							}}
							onstop={() => void controller.stop()}
							onworking={(text) => (controller.working = text)}
							ondraft={(draft) => (controller.openDraft = draft)}
							references={controller.activeReferences}
							onremovereference={(index) => controller.removeReference(index)}
							focusToken={controller.dockFocusToken}
							{models}
							layoutId={pending.key}
							adaptive={adaptiveDock}
							onwiden={(wide) => (wideDock = wide)}
							{columnHeight}
							images={controller.dockImagesFor(pending.key)}
							acceptsImages={controller.composerAcceptsImages}
						/>
					{/key}
				{:else if controller.activeProblem}
					{#key controller.activeProblem.toolCallId}
						<PracticeDock
							statement={controller.activeProblem.statement}
							entryId={controller.activeProblem.entryId}
							bind:thinking={controller.thinkingDraft}
							expanded={dockExpanded}
							busy={controller.busy}
							compacting={controller.compacting}
							modelMenuOpen={controller.modelMenuOpen}
							onexpand={() => void expand()}
							oncollapse={() => void collapse()}
							onsubmit={() => void controller.sendThinking()}
							onaction={(action) => void controller.sendThinking(action)}
							onstop={() => void controller.stop()}
							references={controller.activeReferences}
							onremovereference={(index) => controller.removeReference(index)}
							focusToken={controller.dockFocusToken}
							{models}
							{columnHeight}
							images={controller.dockImagesFor(controller.activeProblem.toolCallId)}
							acceptsImages={controller.composerAcceptsImages}
						/>
					{/key}
				{:else}
					<Composer
						bind:draft={controller.draft}
						busy={controller.busy}
						compacting={controller.compacting}
						disabled={controller.loading}
						nextReady={controller.nextReady}
						onnext={() => void controller.sendNext()}
						placeholder={controller.nextReady
							? 'Ask anything, or press Enter for the next one.'
							: 'Ask, answer, or steer the lesson…'}
						queuedSteers={controller.queuedSteers}
						onrevertsteer={(id) => (revertId = id)}
						references={controller.pendingReferences}
						onremovereference={(index) => controller.removeReference(index)}
						images={controller.images}
						acceptsImages={controller.composerAcceptsImages}
						onattachfile={panel?.attachFiles}
						onattachfolder={panel?.attachFolder}
						focusToken={controller.composerFocusToken}
						onsend={() => void controller.send()}
						onstop={() => void controller.stop()}
						{models}
					/>
				{/if}
				<StatsBar
					sessionId={id}
					busy={controller.busy || controller.compacting}
					pick={controller.modelPick}
				/>
			</div>
		</div>
		{#if abortTarget}
			<AbortTurnDialog
				mode={abortTarget === 'turn' ? 'turn' : 'key' in abortTarget ? 'question' : 'problem'}
				busy={controller.busy}
				onclose={() => (abortTarget = undefined)}
				onconfirm={confirmAbort}
			/>
		{/if}
		{#if revertId}
			{@const target = revertId}
			<RevertDialog
				unsent={controller.unsentLosses(target)}
				preview={() => controller.previewRevert(target)}
				revert={(version, requestId, extract) =>
					controller.revert(target, version, requestId, extract)}
				onclose={async (reverted) => {
					revertId = undefined;
					if (!reverted) return;
					await expand();
					controller.focusInput();
				}}
			/>
		{/if}
		<LessonSelection
			viewport={lesson}
			canAsk={controller.canAddReference}
			segmentFor={(entryId) => controller.record?.side_segments.by_entry[entryId]}
			onask={(reference) => controller.addReference(reference)}
			onsidechat={openSide}
		/>
		{#if controller.setupOpen}<SetupDialog
				onclose={() => (controller.setupOpen = false)}
				ondone={() => (controller.setupOpen = false)}
			/>{/if}
	</section>
{/if}
