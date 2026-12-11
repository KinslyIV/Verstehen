<script lang="ts">
	import { untrack, type Snippet } from 'svelte';
	import { ArrowDown, Check, Play, Square } from '@lucide/svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import Nodes from '#lib/markdown/nodes.svelte';
	import { cn } from '#lib/utils.js';
	import { hasOpenOverlay, isTypingSurface, questionShortcut } from './keyboard.js';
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
	import {
		QC_CONTEXT,
		QC_LABEL,
		QC_OPTION_CONTENT,
		QC_OPTION_LETTER,
		QC_OPTION_LIST,
		QC_OPTION_MARK,
		QC_OPTION_ROW,
		QC_QUESTION
	} from './question-card.js';
	import { QuestionLayoutState, type QuestionLayoutRequest } from './question-layout.svelte.js';
	import {
		ANSWER_COLUMN_FRAME,
		ANSWER_OPTIONS_PAD,
		CONFIDENCE_ROW_PAD,
		QUESTION_COLUMN_PAD,
		STACKED_AREA_PAD,
		type QuestionLayout
	} from './question-layout.js';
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
		onsubmit,
		onstop,
		onworking,
		references = [],
		onremovereference,
		focusToken = 0,
		models,
		layoutId,
		layoutRequest = null,
		onlayout,
		columnHeight = 0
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
		onsubmit: (answer: QuestionAnswer, draft: QuestionDraft) => void;
		onstop: () => void;
		onworking?: (text: string) => void;
		/** The passages quoted for this question; they are sent with its answer. */
		references?: Reference[];
		onremovereference?: (index: number) => void;
		/** Changes when a quote is added, so the visible field takes focus. */
		focusToken?: number;
		models?: Snippet;
		/** Cache identity of this question's measurements. */
		layoutId?: string;
		/** The adaptive layout's budget; null leaves the card at its default width. */
		layoutRequest?: QuestionLayoutRequest | null;
		/** Reports the solved layout (null when off, folded, or unmounted). */
		onlayout?: (layout: QuestionLayout | null) => void;
		/** The transcript's height: the dock's whole height budget. 0 leaves the caps at their default. */
		columnHeight?: number;
	} = $props();
	let draft = $state(untrack(() => initialDraft ?? emptyDraft()));
	let revealed = $state(untrack(() => revealArrival(wasQuestion).revealed));
	const revealPending = $derived(requiresReveal && !revealed);
	const expanded = $derived(!revealPending && followsBottom);
	let row = $state<number | null>(null);
	let root = $state<HTMLDivElement | null>(null);
	let otherInput = $state<HTMLInputElement | null>(null);
	let thinkingInput = $state<HTMLTextAreaElement | null>(null);
	let textInput = $state<HTMLTextAreaElement | null>(null);
	let readingInput = $state<HTMLTextAreaElement | null>(null);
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
	const canSubmit = $derived(
		isText
			? !!draft.text.trim()
			: draft.selection.dontKnow ||
					draft.selection.selected.size > 0 ||
					(draft.selection.otherSelected && !!draft.other.trim())
	);
	$effect(() => {
		onworking?.((isText ? draft.text : draft.thinking).trim());
		return () => onworking?.('');
	});
	const rowClass = cn(
		QC_OPTION_ROW,
		'outline-none transition-colors hover:bg-accent/50 focus-visible:ring-1 focus-visible:ring-ring'
	);

	let switchPosition: { anchors: Anchor[]; focused: Element | null } | null = null;
	let readingPosition: Anchor[] | null = null;
	let holdingPosition = false;
	let holdingArrangement = false;
	let stopHeightHold: (() => void) | null = null;
	const request = $derived(expanded ? layoutRequest : null);
	const adapting = $derived(request !== null);
	const layoutState = new QuestionLayoutState(() => ({
		cacheId: layoutId ?? '',
		request: layoutId ? request : null,
		identity: question,
		live: () =>
			card && questionPart
				? {
						root: card,
						question: questionPart,
						options: optionsPart,
						observe: [questionPart, optionsPart]
					}
				: null,
		parts: (live) => ({ ...live, confidence: confidencePart }),
		onSwitch: (_, to) => {
			const anchors =
				readingPosition ??
				(questionPart
					? captureReadingPosition(questionPart, optionsPart, to?.kind === 'columns')
					: []);
			switchPosition = {
				anchors:
					to?.kind === 'columns'
						? anchors
						: anchors.filter((a) => a.edge === 'top' && a.section === questionPart),
				focused: (viewport ?? card) && visibleFocused((viewport ?? card)!)
			};
		}
	}));
	const columns = $derived(layoutState.layout?.kind === 'columns' ? layoutState.layout : null);
	const arrangement = $derived(columns ? 'columns' : 'stacked');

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
		const measure = () =>
			syncDockHeight(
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

	$effect(() => onlayout?.(layoutState.layout));
	$effect(() => () => onlayout?.(null));

	$effect(() => {
		if (!adapting || !questionPart) return;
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
		if (!anchors.length && !focused) return;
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

	function readingKey(event: KeyboardEvent & { currentTarget: HTMLTextAreaElement }) {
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
			event.currentTarget.blur();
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
		if (busy || modelMenuOpen || hasOpenOverlay()) return;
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
			selected && 'border-primary bg-accent',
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
			QC_OPTION_MARK,
			square ? 'rounded-sm' : 'rounded-full',
			selected ? 'border-primary bg-primary text-primary-foreground' : 'border-muted-foreground/40'
		)}
	>
		{#if letter}
			<span
				data-option-letter={letter}
				class={cn(QC_OPTION_LETTER, !selected && 'text-muted-foreground')}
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
	<div class={QC_OPTION_CONTENT}>
		<ToolContent content={option.label} />
		{#if option.description}<ToolContent
				content={option.description}
				class="mt-1 text-xs text-muted-foreground"
			/>{/if}
	</div>
{/snippet}

<div
	class="mx-auto w-full max-w-[var(--verstehen-dock-max,48rem)] shrink-0 px-6 pt-2 pb-6 transition-[max-width] duration-120 ease-[cubic-bezier(0.2,0.8,0.2,1)] motion-reduce:transition-none max-md:px-3 max-md:pb-[calc(0.75rem+var(--safe-bottom))]"
	bind:this={root}
>
	<div bind:this={viewport} data-dock-viewport="" class="overscroll-contain">
		<div bind:this={body}>
			{#if requiresReveal}
				<InputGroup.Root class="mb-2 bg-card" data-testid="reading-thinking-field">
					<InputGroup.Addon align="block-start" class="text-xs font-medium uppercase">
						Thinking while reading
					</InputGroup.Addon>
					{#if revealPending}<ReferenceChips
							{references}
							testid="dock-references"
							onremove={(index) => onremovereference?.(index)}
						/>{/if}
					<InputGroup.Textarea
						bind:ref={readingInput}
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
					class="h-auto w-full justify-start gap-3 rounded-xl bg-card px-4 py-3"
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
					class="w-full justify-start gap-3 rounded-xl bg-card"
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
				data-question-layout={columns ? 'columns' : 'stacked'}
				class="relative rounded-xl border bg-card shadow-sm"
			>
				<div
					data-dock-scroll-area={columns ? undefined : ''}
					data-testid={columns ? 'question-columns' : undefined}
					data-dock-height-region={columns ? '' : undefined}
					class={columns
						? 'grid'
						: cn(
								'max-h-[var(--dock-max-h,42dvh)] overflow-y-auto overscroll-contain',
								STACKED_AREA_PAD
							)}
					style:grid-template-columns={columns ? `minmax(0, 1fr) ${columns.answer}px` : undefined}
				>
					<div
						data-dock-scroll-area={columns ? '' : undefined}
						class={columns
							? cn(
									'max-h-[var(--dock-max-h,42dvh)] min-w-0 overflow-y-auto overscroll-contain',
									QUESTION_COLUMN_PAD
								)
							: 'contents'}
					>
						<div bind:this={questionPart} data-question-part="" data-source-entry-id={entryId}>
							<div class={cn(QC_LABEL, 'select-none')}>
								{label}{mode === 'multi-select' ? ' · select all that apply' : ''}
							</div>
							<div class={QC_QUESTION}><ToolContent content={question.question} /></div>
							{#if question.details}<div class={QC_CONTEXT}>
									<ToolContent content={question.details} />
								</div>{/if}
						</div>
					</div>
					{#if !isText}
						{@const trailing = question.options.length}
						<div
							class={columns
								? cn('max-h-[var(--dock-max-h,42dvh)] min-h-0 min-w-0', ANSWER_COLUMN_FRAME)
								: 'contents'}
						>
							<div
								data-dock-scroll-area={columns ? '' : undefined}
								class={columns
									? cn(
											'flex min-h-0 flex-col overflow-y-auto overscroll-contain',
											ANSWER_OPTIONS_PAD
										)
									: 'contents'}
							>
								<div bind:this={optionsPart} data-question-options="">
									<div
										class={QC_OPTION_LIST}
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
									<div
										bind:this={confidencePart}
										data-question-confidence=""
										class={CONFIDENCE_ROW_PAD}
									>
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
					onsubmit={(event) => {
						event.preventDefault();
						submit();
					}}
				>
					<InputGroup.Root class="bg-background/60">
						<InputGroup.Addon align="block-start" class="text-xs font-medium uppercase">
							{isText ? 'Your answer' : 'Your thinking'}
						</InputGroup.Addon>
						{#if !revealPending}<ReferenceChips
								{references}
								testid="dock-references"
								onremove={(index) => onremovereference?.(index)}
							/>{/if}
						{#if isText}
							<InputGroup.Textarea
								bind:ref={textInput}
								bind:value={draft.text}
								aria-label="Your answer"
								placeholder="Type your answer…"
								class="max-h-40 min-h-10 px-3"
								onkeydown={fieldKey}
							/>
						{:else}
							<InputGroup.Textarea
								bind:ref={thinkingInput}
								bind:value={draft.thinking}
								aria-label="Your thinking"
								placeholder="Why this answer? Whatever comes to mind."
								class={cn('max-h-40 px-3', teach ? 'min-h-[4.5rem]' : 'min-h-10')}
								onkeydown={fieldKey}
							/>
						{/if}
						<InputGroup.Addon align="block-end" class="flex-wrap">
							<span aria-hidden="true" class="text-xs font-normal text-muted-foreground">
								{compacting ? 'compacting session…' : '↵ submits · ⇧↵ newline'}
							</span>
							<div class="ml-auto flex items-center gap-2">
								{@render models?.()}
								{#if busy}<Button
										type="button"
										size="icon-sm"
										variant="ghost"
										aria-label="Stop"
										onclick={onstop}
									>
										<Square class="size-4" />
									</Button>{/if}
								<Button type="submit" size="sm" disabled={!canSubmit || busy || compacting}>
									Submit answer
								</Button>
							</div>
						</InputGroup.Addon>
					</InputGroup.Root>
				</form>
			</div>
		</div>
	</div>
</div>
