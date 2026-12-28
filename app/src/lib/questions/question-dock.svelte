<script lang="ts">
	import { onMount, untrack, type Snippet } from 'svelte';
	import { ArrowDown, Check, ChevronDown, Play } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import DockFooter from '#lib/questions/dock-footer.svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import MarkdownInput from '#lib/components/markdown-input.svelte';
	import Nodes from '#lib/markdown/nodes.svelte';
	import { cn } from '#lib/utils.js';
	import { hasOpenOverlay, isInert, isTypingSurface, questionShortcut } from './keyboard.js';
	import { revealArrival } from './question-input.js';
	import { questionPreview } from './question-preview.js';
	import {
		buildAnswer,
		CONFIDENCE_STOPS,
		displayedOptionLetter,
		emptyDraft,
		questionLabel,
		toggleDontKnow,
		toggleOption,
		toggleOther,
		type Option,
		type Question,
		type QuestionDraft
	} from './question-core.js';
	import type { QuestionAnswer, Reference } from '#lib/api/client.js';
	import ReferenceChips from '#lib/references/reference-chips.svelte';
	import { quoteCount } from '#lib/references/reference.js';
	import { pasteImages, type ComposerImages } from '#lib/session/composer-images.svelte.js';
	import PendingImages from '#lib/session/pending-images.svelte';
	import ConfidenceSlider from './confidence-slider.svelte';
	import { clearDockHeight, DOCK_HEIGHT_REGION, syncDockHeight } from './dock-height.js';
	import {
		captureReadingPosition,
		holdAcrossSwitch,
		restoreReadingPosition,
		revealFocused,
		trackReadingPosition,
		visibleFocused,
		type Anchor
	} from './dock-switch.js';
	import { QuestionColumns } from './question-layout.svelte.js';
	import ToolContent from './tool-content.svelte';

	let {
		question,
		entryId,
		initialDraft,
		expanded: followsBottom,
		teach = false,
		requiresReveal = false,
		wasQuestion = false,
		busy,
		compacting = false,
		modelMenuOpen,
		onexpand,
		oncollapse,
		onsubmit,
		onstop,
		onworking,
		ondraft,
		references = [],
		onremovereference,
		focusToken = 0,
		models,
		layoutId,
		adaptive = false,
		onwiden,
		columnHeight = 0,
		images,
		acceptsImages = true
	}: {
		question: Question;
		/** The tutor entry that asked the question, for quoting it. */
		entryId?: string;
		initialDraft?: QuestionDraft;
		expanded: boolean;
		teach?: boolean;
		requiresReveal?: boolean;
		wasQuestion?: boolean;
		busy: boolean;
		compacting?: boolean;
		modelMenuOpen: boolean;
		onexpand: () => void;
		oncollapse?: () => void;
		onsubmit: (answer: QuestionAnswer, draft: QuestionDraft) => void;
		onstop: () => void;
		onworking?: (text: string) => void;
		/** Receives the live draft once, on mount; later edits change that same object. */
		ondraft?: (draft: QuestionDraft) => void;
		/** The passages quoted for this question; they are sent with its answer. */
		references?: Reference[];
		onremovereference?: (index: number) => void;
		/** Changes when a quote is added, so the visible field takes focus. */
		focusToken?: number;
		models?: Snippet;
		/** Identity of this question's layout decision. */
		layoutId?: string;
		/** Whether the card may widen and split into columns (setting on, not on a phone). */
		adaptive?: boolean;
		/** Whether the dock should widen for a tall question (false when folded or unmounted). */
		onwiden?: (wide: boolean) => void;
		/** The transcript's height: the dock's whole height budget. 0 leaves the caps at their default. */
		columnHeight?: number;
		/** Images attached to the answer; a free-text answer may be images alone. */
		images?: ComposerImages;
		acceptsImages?: boolean;
	} = $props();
	let draft = $state(untrack(() => initialDraft ?? emptyDraft()));
	let revealed = $state(untrack(() => revealArrival(wasQuestion).revealed));
	const revealPending = $derived(requiresReveal && !revealed);
	const expanded = $derived(!revealPending && followsBottom);
	let row = $state<number | null>(null);
	let root = $state<HTMLDivElement | null>(null);
	let otherInput = $state<HTMLInputElement | null>(null);
	let thinkingInput = $state<MarkdownInput | null>(null);
	let textInput = $state<MarkdownInput | null>(null);
	let readingInput = $state<MarkdownInput | null>(null);
	let card = $state<HTMLDivElement | null>(null);
	let viewport = $state<HTMLDivElement | null>(null);
	let body = $state<HTMLDivElement | null>(null);
	let questionPart = $state<HTMLDivElement | null>(null);
	let optionsPart = $state<HTMLDivElement | null>(null);
	let confidencePart = $state<HTMLDivElement | null>(null);
	const label = $derived(questionLabel(question.kind, question.tool, question.questionType));
	const mode = $derived(question.mode === 'multi-select' ? 'multi-select' : 'single-select');
	const isText = $derived(question.mode === 'text');
	const rowCount = $derived(isText ? 0 : question.options.length + 1);
	const preview = $derived(!expanded ? questionPreview(question.question) : []);
	const imagesBlockSubmit = $derived(
		!!images && (images.blocked || (!acceptsImages && images.items.length > 0))
	);
	const canSubmit = $derived(
		!imagesBlockSubmit &&
			(isText
				? !!draft.text.trim() || !!images?.items.length
				: draft.selection.dontKnow ||
					draft.selection.selected.size > 0 ||
					(draft.selection.otherSelected && !!draft.other.trim()))
	);
	$effect(() => {
		onworking?.((isText ? draft.text : draft.thinking).trim());
		return () => onworking?.('');
	});
	onMount(() => ondraft?.(draft));
	const rowClass = cn(
		'flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left text-sm',
		'outline-none transition-colors hover:bg-accent/50 focus-visible:ring-1 focus-visible:ring-ring'
	);

	let switchPosition: { anchors: Anchor[]; focused: Element | null } | null = null;
	let readingPosition: Anchor[] | null = null;
	let holdingPosition = false;
	let holdingArrangement = false;
	let stopHeightHold: (() => void) | null = null;
	const adapting = $derived(adaptive && expanded && !isText);
	const questionColumns = new QuestionColumns(() => ({
		id: layoutId,
		enabled: adapting,
		card,
		question: questionPart,
		answer: [optionsPart, confidencePart]
	}));
	const columns = $derived(questionColumns.columns);
	const arrangement = $derived(columns ? 'columns' : 'stacked');

	/** Before the arrangement changes, while the DOM still shows the old one: what was on screen. */
	let shownColumns = false;
	$effect.pre(() => {
		const toColumns = columns;
		if (toColumns === shownColumns) return;
		shownColumns = toColumns;
		untrack(() => {
			const anchors =
				readingPosition ??
				(questionPart ? captureReadingPosition(questionPart, optionsPart, toColumns) : []);
			const host = viewport ?? card;
			const visible = toColumns ? anchors : anchors.filter((a) => a.edge === 'top');
			const focused = host && visibleFocused(host);
			switchPosition = visible.length || focused ? { anchors: visible, focused } : null;
		});
	});

	$effect(() => () => stopHeightHold?.());

	let seenFocusToken = untrack(() => focusToken);
	$effect(() => {
		if (focusToken === seenFocusToken) return;
		seenFocusToken = focusToken;
		untrack(() =>
			(revealPending ? readingInput : isText ? textInput : thinkingInput)?.focus({
				preventScroll: true
			})
		);
	});

	/** The card scrolls inside the transcript's height: caps follow every size change that moves them. */
	$effect(() => {
		void arrangement;
		const [block, frame, content, panel] = [root?.parentElement, viewport, body, card];
		if (!block || !frame || !content || !panel) return;
		if (!columnHeight) return clearDockHeight(frame);
		let raf = 0;
		const measure = () => {
			const wasWhole = frame.style.overflowY === 'auto';
			const focusedBefore = wasWhole ? visibleFocused(frame) : null;
			const budget = syncDockHeight(
				{ block, viewport: frame, body: content, card: panel },
				columnHeight,
				expanded,
				(toWhole) => {
					if (!expanded || !questionPart || holdingArrangement || switchPosition) return;
					stopHeightHold?.();
					const anchors = captureReadingPosition(questionPart, optionsPart, !toWhole && !!columns);
					const focused = visibleFocused(frame);
					if (!anchors.length && !focused) return;
					return () => {
						holdingPosition = true;
						stopHeightHold = holdAcrossSwitch(
							frame,
							() => {
								restoreReadingPosition(anchors);
								if (focused && frame.ownerDocument.activeElement === focused) revealFocused(frame);
							},
							{
								onStop: () => {
									holdingPosition = false;
									stopHeightHold = null;
								}
							}
						);
					};
				}
			);
			if (
				wasWhole &&
				budget.scrollWholeContent &&
				focusedBefore?.closest('form') &&
				frame.ownerDocument.activeElement === focusedBefore
			) {
				revealFocused(frame);
			}
		};
		const schedule = () => {
			if (raf) return;
			raf = requestAnimationFrame(() => {
				raf = 0;
				measure();
			});
		};
		measure();
		const observer = new ResizeObserver(schedule);
		for (const element of [block, frame, content, panel, panel.querySelector(DOCK_HEIGHT_REGION)]) {
			if (element) observer.observe(element);
		}
		return () => {
			if (raf) cancelAnimationFrame(raf);
			observer.disconnect();
		};
	});

	$effect(() => onwiden?.(adapting && questionColumns.tall));
	$effect(() => () => onwiden?.(false));

	$effect(() => {
		if (!expanded || isText || !questionPart) return;
		return trackReadingPosition(
			questionPart,
			() => optionsPart,
			(anchors) => {
				if (!holdingPosition) readingPosition = anchors;
			}
		);
	});

	/** After a switch the nodes are the same but another element scrolls: put the reading position back. */
	$effect(() => {
		void arrangement;
		const position = switchPosition;
		switchPosition = null;
		const host = viewport ?? card;
		if (!position || !host) return;
		const { anchors, focused } = position;
		stopHeightHold?.();
		stopHeightHold = null;
		holdingPosition = true;
		holdingArrangement = true;
		return holdAcrossSwitch(
			host,
			() => {
				restoreReadingPosition(anchors);
				if (focused && host.ownerDocument.activeElement === focused) revealFocused(host);
			},
			{
				onStop: () => {
					holdingPosition = false;
					holdingArrangement = false;
				}
			}
		);
	});

	function submit() {
		if (!canSubmit || busy || compacting) return;
		onsubmit(
			buildAnswer(question, {
				dontKnow: draft.selection.dontKnow,
				values: [...draft.selection.selected].map((i) => question.options[i]!.value),
				other: draft.selection.otherSelected ? draft.other : undefined,
				text: isText ? draft.text : undefined,
				thinking: isText ? undefined : draft.thinking,
				readingThinking: requiresReveal ? draft.readingThinking : undefined,
				confidence: question.kind === 'quiz' ? CONFIDENCE_STOPS[draft.confidenceIndex] : undefined
			}),
			{
				...$state.snapshot(draft),
				selection: { ...draft.selection, selected: new Set(draft.selection.selected) }
			}
		);
	}

	function openQuestion() {
		revealed = true;
		onexpand();
	}

	function readingKey(event: KeyboardEvent) {
		if (event.isComposing || modelMenuOpen || hasOpenOverlay()) return;
		if (event.key === 'Escape') {
			event.preventDefault();
			event.stopPropagation();
			return;
		}
		if (event.key !== 'Enter') return;
		if (!expanded && (!event.shiftKey || event.ctrlKey || event.metaKey)) {
			event.preventDefault();
			openQuestion();
		} else if (event.ctrlKey || event.metaKey) {
			event.preventDefault();
			readingInput?.blur();
		}
	}

	function act(index: number) {
		if (index < question.options.length) {
			draft.selection = toggleOption(mode, draft.selection, index);
		} else if (question.kind === 'quiz') {
			draft.selection = toggleDontKnow(draft.selection);
		} else if (draft.selection.otherSelected) {
			draft.selection = { ...draft.selection, otherSelected: false, dontKnow: false };
		} else {
			selectOther();
		}
	}

	function selectOther() {
		draft.selection = toggleOther(mode, draft.selection);
		if (draft.selection.otherSelected) otherInput?.focus();
	}

	function rowsAt(index: number) {
		return root?.querySelector<HTMLElement>(`[data-question-row="${index}"]`);
	}

	function keyboard(event: KeyboardEvent) {
		if (busy || modelMenuOpen || hasOpenOverlay() || isInert(root)) return;
		const target = event.target as HTMLElement | null;
		if (!expanded) {
			if (
				event.key === 'Enter' &&
				!event.defaultPrevented &&
				!event.isComposing &&
				!event.altKey &&
				(!event.shiftKey || event.ctrlKey || event.metaKey) &&
				!isTypingSurface(target) &&
				!target?.closest('button, a')
			) {
				event.preventDefault();
				openQuestion();
			}
			return;
		}
		const shortcut = questionShortcut(
			event,
			rowCount,
			row,
			question.kind === 'quiz' && !draft.selection.dontKnow,
			canSubmit
		);
		if (!shortcut) return;
		event.preventDefault();
		switch (shortcut.type) {
			case 'submit':
				submit();
				break;
			case 'pick':
				act(shortcut.index);
				break;
			case 'thinking':
				thinkingInput?.focus();
				break;
			case 'focus':
			case 'walk':
				row = shortcut.index;
				rowsAt(row)?.scrollIntoView({ block: 'nearest' });
				if (shortcut.type === 'focus' || target?.closest('[data-question-row]')) {
					if (question.kind === 'ask' && row === question.options.length) otherInput?.focus();
					else rowsAt(row)?.focus();
				}
				break;
			case 'confidence':
				draft.confidenceIndex = Math.max(
					0,
					Math.min(CONFIDENCE_STOPS.length - 1, draft.confidenceIndex + shortcut.step)
				);
				confidencePart?.scrollIntoView({ block: 'nearest' });
				break;
		}
	}

	function fieldKey(event: KeyboardEvent) {
		if (
			!event.isComposing &&
			event.key === 'Enter' &&
			(!event.shiftKey || event.ctrlKey || event.metaKey)
		) {
			event.preventDefault();
			submit();
		}
	}

	function otherKey(event: KeyboardEvent & { currentTarget: HTMLInputElement }) {
		if (event.key === 'Escape' && !modelMenuOpen && !hasOpenOverlay()) {
			event.preventDefault();
			event.stopPropagation();
			event.currentTarget.blur();
			row = question.options.length;
		}
		if (event.key === 'Enter' && !event.isComposing) {
			event.preventDefault();
			submit();
		}
	}

	function selectionClass(selected: boolean, index: number, dashed = false) {
		return cn(
			rowClass,
			dashed && 'border-dashed',
			selected && 'border-foreground/60 bg-accent',
			!selected && row === index && 'bg-accent/40 ring-1 ring-border'
		);
	}
</script>

<svelte:window onkeydown={keyboard} />

{#snippet indicator(selected: boolean, square: boolean, letter?: string)}
	{#if letter}<span class="sr-only select-none">{letter}. </span>{/if}
	<span
		aria-hidden="true"
		data-option-mark=""
		class={cn(
			'flex size-5 shrink-0 items-center justify-center border select-none',
			square ? 'rounded-sm' : 'rounded-full',
			selected ? 'border-primary bg-primary text-primary-foreground' : 'border-muted-foreground/60'
		)}
	>
		{#if letter}
			<span
				data-option-letter={letter}
				class={cn('text-xs leading-none font-medium', !selected && 'text-muted-foreground')}
			>
				{letter}
			</span>
		{:else if selected}
			{#if square}<Check class="size-3" />{:else}<span class="size-1.5 rounded-full bg-current"
				></span>{/if}
		{/if}
	</span>
{/snippet}

{#snippet optionContent(option: Option)}
	<div class="min-w-0 flex-1">
		<ToolContent content={option.label} />
		{#if option.description}<ToolContent
				content={option.description}
				class="mt-1 text-xs text-muted-foreground"
			/>{/if}
	</div>
{/snippet}

<div
	class="mx-auto w-full max-w-[var(--verstehen-dock-max,48rem)] shrink-0 px-6 pt-2 pb-0 transition-[max-width] duration-120 ease-[cubic-bezier(0.2,0.8,0.2,1)] motion-reduce:transition-none max-md:px-3"
	bind:this={root}
	data-model-shortcuts
>
	<div bind:this={viewport} data-dock-viewport="" class="overscroll-contain">
		<div bind:this={body}>
			{#if requiresReveal}
				<InputGroup.Root
					class="pointer-events-auto mb-2 bg-card shadow-sm dark:bg-card"
					data-testid="reading-thinking-field"
				>
					<InputGroup.Addon align="block-start" class="text-xs font-medium">
						Thinking while reading
					</InputGroup.Addon>
					{#if revealPending}<ReferenceChips
							{references}
							testid="dock-references"
							onremove={(index) => onremovereference?.(index)}
						/>{/if}
					<MarkdownInput
						bind:this={readingInput}
						bind:value={draft.readingThinking}
						aria-label="Thinking while reading"
						placeholder="Whatever comes to mind as you read."
						class="max-h-40 min-h-8 px-3 pt-0"
						onkeydown={readingKey}
					/>
				</InputGroup.Root>
			{/if}
			{#if revealPending}
				<Button
					variant="outline"
					data-testid="teach-check-reveal"
					class="pointer-events-auto h-auto w-full justify-start gap-3 rounded-xl bg-card px-4 py-3 shadow-sm"
					onclick={openQuestion}
				>
					<span
						class="flex size-7 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary"
					>
						<Play class="size-3.5" />
					</span>
					<span class="min-w-0 flex-1 text-left">
						<span class="block">Check your understanding</span>
						<span class="block truncate text-xs text-muted-foreground">
							<Nodes nodes={preview} />
						</span>
					</span>
					<span class="flex shrink-0 items-center gap-1.5 text-xs">
						Open <ArrowDown class="size-3" />
					</span>
				</Button>
			{:else if !expanded}
				<Button
					variant="outline"
					data-testid="question-dock-bar"
					class="pointer-events-auto w-full justify-start gap-3 rounded-xl bg-card shadow-sm"
					onclick={openQuestion}
				>
					<span class="text-xs font-medium text-muted-foreground">{label}</span>
					<span class="min-w-0 flex-1 truncate text-left [&_.katex]:align-middle">
						<Nodes nodes={preview} />
					</span>
					{#if references.length}<span
							data-testid="dock-quote-count"
							class="shrink-0 text-xs text-muted-foreground"
						>
							{quoteCount(references.length)}
						</span>{/if}
					<span class="flex shrink-0 items-center gap-1.5">
						Answer <ArrowDown class="size-3" />
					</span>
				</Button>
			{/if}
			<div
				hidden={!expanded}
				bind:this={card}
				data-testid="question-dock"
				data-question-layout={arrangement}
				class="pointer-events-auto relative rounded-xl border bg-card shadow-sm"
			>
				<div class="flex items-center justify-between gap-2 px-4 pt-2.5 pb-1">
					<div class="text-xs font-medium text-muted-foreground select-none">
						{label}{mode === 'multi-select' ? ' · select all that apply' : ''}
					</div>
					{#if oncollapse}
						<Button
							type="button"
							size="icon-sm"
							variant="ghost"
							class="-my-1.5 -mr-2 text-muted-foreground hover:text-foreground coarse:-my-1"
							aria-label="Collapse question"
							title="Collapse question"
							data-testid="dock-collapse"
							onclick={oncollapse}
						>
							<ChevronDown class="size-4" />
						</Button>
					{/if}
				</div>
				<div
					data-dock-scroll-area={columns ? undefined : ''}
					data-testid={columns ? 'question-columns' : undefined}
					data-dock-height-region={columns ? '' : undefined}
					class={columns
						? 'grid grid-cols-[minmax(0,3fr)_minmax(23rem,2fr)]'
						: 'overscroll-y-[var(--dock-overscroll,contain)] max-h-[var(--dock-max-h,42dvh)] overflow-y-auto px-4 pt-1'}
				>
					<div
						data-dock-scroll-area={columns ? '' : undefined}
						class={columns
							? 'overscroll-y-[var(--dock-overscroll,contain)] max-h-[var(--dock-max-h,42dvh)] min-w-0 overflow-y-auto pt-1 pr-3 pb-2 pl-4'
							: 'contents'}
					>
						<div bind:this={questionPart} data-question-part="" data-source-entry-id={entryId}>
							<div class="mb-3 font-medium"><ToolContent content={question.question} /></div>
							{#if question.details}<div class="mb-3 text-sm text-muted-foreground">
									<ToolContent content={question.details} />
								</div>{/if}
						</div>
					</div>
					{#if !isText}
						{@const trailing = question.options.length}
						<div
							class={columns
								? 'flex max-h-[var(--dock-max-h,42dvh)] min-h-0 min-w-0 flex-col justify-center'
								: 'contents'}
						>
							<div
								data-dock-scroll-area={columns ? '' : undefined}
								class={columns
									? 'overscroll-y-[var(--dock-overscroll,contain)] flex min-h-0 flex-col overflow-y-auto pt-1 pr-4 pl-3'
									: 'contents'}
							>
								<div bind:this={optionsPart} data-question-options="">
									<div
										class="flex flex-col gap-2 pb-2"
										role={mode === 'multi-select' ? 'group' : 'radiogroup'}
										aria-label="Answer options"
									>
										{#each question.options as option, i (option.value)}
											{@const selected = draft.selection.selected.has(i)}
											{@const letter = displayedOptionLetter(question.optionOrder, i + 1)}
											<div
												role={mode === 'multi-select' ? 'checkbox' : 'radio'}
												aria-checked={selected}
												tabindex="-1"
												data-question-row={i}
												class={selectionClass(selected, i)}
												onclick={(event) => {
													if (!(event.target as HTMLElement).closest('a, button, input')) act(i);
												}}
												onkeydown={(event) => {
													if (
														event.key === ' ' &&
														event.target === event.currentTarget &&
														!event.defaultPrevented &&
														!event.altKey &&
														!event.ctrlKey &&
														!event.metaKey
													) {
														event.preventDefault();
														row = i;
														act(i);
													}
												}}
											>
												{@render indicator(selected, mode === 'multi-select', letter)}
												{@render optionContent(option)}
											</div>
										{/each}
										{#if question.kind === 'quiz'}
											<button
												type="button"
												data-question-row={trailing}
												aria-pressed={draft.selection.dontKnow}
												class={selectionClass(draft.selection.dontKnow, trailing, true)}
												onclick={() => act(trailing)}
											>
												{@render indicator(draft.selection.dontKnow, false)}
												<span>I don't know</span>
											</button>
										{:else}
											<div
												data-question-row={trailing}
												class={selectionClass(
													draft.selection.otherSelected,
													trailing,
													!draft.selection.otherSelected
												)}
											>
												<button
													type="button"
													class="flex items-center gap-2"
													aria-pressed={draft.selection.otherSelected}
													onclick={selectOther}
												>
													{@render indicator(
														draft.selection.otherSelected,
														mode === 'multi-select'
													)}
													Other…
												</button>
												<Input
													bind:ref={otherInput}
													value={draft.other}
													class="h-5 min-w-0 flex-1 border-0 bg-transparent px-0 shadow-none focus-visible:ring-0 dark:bg-transparent"
													aria-label="Type your own answer"
													placeholder="Type your own answer…"
													oninput={(event) => {
														draft.other = event.currentTarget.value;
														if (!draft.selection.otherSelected)
															draft.selection = toggleOther(mode, draft.selection);
													}}
													onkeydown={otherKey}
												/>
											</div>
										{/if}
									</div>
								</div>
								{#if question.kind === 'quiz'}
									<div bind:this={confidencePart} data-question-confidence="" class="pt-1.5 pb-3.5">
										<ConfidenceSlider
											index={draft.confidenceIndex}
											disabled={draft.selection.dontKnow}
											onchange={(index) => (draft.confidenceIndex = index)}
										/>
									</div>
								{/if}
							</div>
						</div>
					{/if}
				</div>
				<form
					class="border-t p-2"
					onfocusin={() => {
						if (viewport?.style.overflowY === 'auto') {
							requestAnimationFrame(() => {
								if (viewport) revealFocused(viewport);
							});
						}
					}}
					onsubmit={(event) => {
						event.preventDefault();
						submit();
					}}
				>
					<InputGroup.Root
						class="bg-background/60"
						onpaste={(event) => {
							if (images)
								pasteImages(
									event,
									(files) => images.add(files, acceptsImages),
									(message) => (images.notice = message)
								);
						}}
					>
						<InputGroup.Addon align="block-start" class="text-xs font-medium">
							{isText ? 'Your answer' : 'Your thinking'}
						</InputGroup.Addon>
						{#if !revealPending}<ReferenceChips
								{references}
								testid="dock-references"
								onremove={(index) => onremovereference?.(index)}
							/>{/if}
						{#if images}<PendingImages {images} {acceptsImages} />{/if}
						{#if isText}
							<MarkdownInput
								bind:this={textInput}
								bind:value={draft.text}
								aria-label="Your answer"
								placeholder="Type your answer…"
								class="max-h-40 min-h-10 px-3"
								onkeydown={fieldKey}
							/>
						{:else}
							<MarkdownInput
								bind:this={thinkingInput}
								bind:value={draft.thinking}
								aria-label="Your thinking"
								placeholder="Why this answer? Whatever comes to mind."
								class={cn('max-h-40 px-3', teach ? 'min-h-[4.5rem]' : 'min-h-10')}
								onkeydown={fieldKey}
							/>
						{/if}
						<DockFooter
							submitLabel="Submit answer"
							disabled={!canSubmit || busy || compacting}
							{busy}
							{compacting}
							{onstop}
							{models}
							{images}
							{acceptsImages}
						/>
					</InputGroup.Root>
				</form>
			</div>
		</div>
	</div>
</div>
