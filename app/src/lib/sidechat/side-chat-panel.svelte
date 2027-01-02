<script lang="ts">
	import { tick } from 'svelte';
	import {
		ArrowRight,
		ArrowUp,
		AudioLines,
		LoaderCircle,
		Mic,
		MicOff,
		Paperclip,
		PhoneOff,
		Square,
		X
	} from '@lucide/svelte';
	import { clientMode } from '#lib/api/connection.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as InputGroup from '#lib/components/ui/input-group/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import AssistantMessage from '#lib/markdown/assistant-message.svelte';
	import LearnerMarkdown from '#lib/markdown/learner-markdown.svelte';
	import MarkdownInput from '#lib/components/markdown-input.svelte';
	import { dragOverFiles, dropFiles, pasteImages } from '#lib/session/composer-images.svelte.js';
	import MessageImages from '#lib/session/message-images.svelte';
	import PendingImages from '#lib/session/pending-images.svelte';
	import type { SideChatFeed } from './feed.svelte.js';
	import RevertButton from '#lib/session/revert-button.svelte';
	import RevertDialog from '#lib/session/revert-dialog.svelte';
	import { placeholder, SIDE_QUESTION_MAX_CHARS } from './thread.js';
	import type { JobRecord } from '#lib/api/client.js';
	import type { LessonDemos } from '#lib/jobs/lesson-demos.svelte.js';
	import MarkerCard from '#lib/jobs/marker-card.svelte';
	import { sideJobMarker, sideJobQuestion, workerLabel } from '#lib/jobs/jobs.js';

	let {
		feed,
		acceptsImages = true,
		jobs = [],
		demos
	}: {
		feed: SideChatFeed;
		acceptsImages?: boolean;
		jobs?: JobRecord[];
		demos?: LessonDemos | null;
	} = $props();
	let inverted = $state<Record<string, boolean>>({});
	const jobsByQuestion = $derived(Map.groupBy(jobs, sideJobQuestion));
	const images = $derived(feed.images);
	const voice = $derived(feed.voice);
	const liveAvailable = clientMode() !== 'remote';
	const liveStatus = $derived(
		{
			connecting: 'Connecting…',
			live: voice.muted ? 'Muted' : 'Listening',
			ending: 'Saving…',
			idle: ''
		}[voice.status]
	);
	const deliveryHint = $derived(
		feed.shareWithTutor
			? 'Your tutor will receive this exchange on its next eligible request.'
			: 'New exchanges stay here unless you turn sharing back on. Earlier deliveries stay with your tutor.'
	);
	let reverting = $state<{ threadId: string; exchangeId: string }>();
	let input = $state<MarkdownInput | null>(null);
	let imageInput = $state<HTMLInputElement | null>(null);
	const canSend = $derived(
		(feed.draft.trim() !== '' || images.items.length > 0) &&
			!images.blocked &&
			(acceptsImages || images.items.length === 0)
	);
	const attach = (files: File[]) => images.add(files, acceptsImages);

	async function send() {
		if (canSend) await feed.send();
	}
	let scroller = $state<HTMLDivElement | null>(null);
	let captions = $state<HTMLDivElement | null>(null);

	$effect(() => {
		void voice.captions;
		if (captions) captions.scrollTop = captions.scrollHeight;
	});

	$effect(() => {
		void feed.focusToken;
		input?.focus({ preventScroll: true });
	});

	$effect(() => {
		void [feed.messages, feed.streamText];
		if (scroller && scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 160)
			scroller.scrollTop = scroller.scrollHeight;
	});

	function keydown(event: KeyboardEvent) {
		if (event.isComposing) return;
		if (event.key === 'Enter' && (!event.shiftKey || event.metaKey || event.ctrlKey)) {
			event.preventDefault();
			event.stopPropagation();
			void send();
		} else if (event.key === 'Escape') {
			event.preventDefault();
			event.stopPropagation();
			feed.close();
		}
	}
</script>

<section
	aria-label="Side question"
	data-testid="side-thread"
	class="flex h-full min-h-0 flex-col gap-3 p-4"
>
	<div class="flex shrink-0 items-center gap-1.5 text-[13px] text-muted-foreground">
		<span class="min-w-0 flex-1 truncate font-medium text-foreground">Side question</span>
		{#if liveAvailable && feed.segmentId && voice.status === 'idle'}<Button
				type="button"
				size="xs"
				variant="ghost"
				data-testid="side-live-start"
				title="Talk with the helper by voice (Ctrl+Shift+L)"
				disabled={!feed.canStartLive}
				onclick={() => void feed.startLive()}
			>
				<Mic aria-hidden="true" />
				Live
			</Button>{/if}
		{#if feed.segmentId}<label
				class="flex cursor-pointer items-center gap-1.5"
				title={deliveryHint}
			>
				Send to main
				<Switch
					size="default"
					data-testid="side-share-toggle"
					bind:checked={() => feed.shareWithTutor, (value) => feed.setShareWithTutor(value)}
				/>
			</label>{/if}
		{#if feed.canClose}<Button
				type="button"
				size="icon-xs"
				variant="ghost"
				aria-label="Close side conversation"
				title="Close"
				onclick={() => feed.close()}
			>
				<X aria-hidden="true" />
			</Button>{/if}
	</div>
	{#if !feed.segmentId}
		<p class="text-sm leading-6 text-muted-foreground">
			Start the conversation to ask a side question here.
		</p>
	{:else}
		<p class="text-xs leading-5 text-muted-foreground" data-testid="side-share-hint">
			{deliveryHint}
		</p>
		{#if liveAvailable && voice.status === 'idle'}
			<p class="text-xs leading-5 text-muted-foreground" data-testid="side-live-hint">
				Live counts toward your Codex limit, even when muted. Speech is saved to each step's side
				chat.
			</p>
		{/if}
		{#if voice.error}<p role="alert" class="text-xs text-destructive" data-testid="side-live-error">
				{voice.error}
			</p>{/if}
		{#if voice.status !== 'idle'}
			<div
				data-testid="side-live"
				class="flex shrink-0 flex-col gap-2 rounded-xl border border-border bg-card p-3"
			>
				<div class="flex items-center gap-2 text-sm">
					<AudioLines class="size-4 text-primary" aria-hidden="true" />
					<span data-testid="side-live-status" class="min-w-0 flex-1 truncate">{liveStatus}</span>
					<Button
						type="button"
						size="icon-xs"
						variant="ghost"
						aria-label={voice.muted ? 'Unmute microphone' : 'Mute microphone'}
						aria-pressed={voice.muted}
						title={voice.muted ? 'Unmute microphone' : 'Mute microphone'}
						disabled={voice.status === 'ending'}
						onclick={() => voice.toggleMute()}
					>
						{#if voice.muted}<MicOff aria-hidden="true" />{:else}<Mic aria-hidden="true" />{/if}
					</Button>
					<Button
						type="button"
						size="icon-xs"
						variant="ghost"
						class="text-destructive hover:text-destructive"
						aria-label="Hang up"
						title="Hang up"
						disabled={voice.status === 'ending'}
						onclick={() => void voice.hangUp()}
					>
						<PhoneOff aria-hidden="true" />
					</Button>
				</div>
				{#if voice.captions.length}
					<div
						bind:this={captions}
						role="log"
						aria-label="Live captions"
						data-testid="side-live-captions"
						class="flex max-h-40 flex-col gap-1 overflow-y-auto text-[13px] leading-5"
					>
						{#each voice.captions as caption (caption.id)}
							<p
								data-testid="side-live-caption"
								data-role={caption.role}
								class={caption.final ? '' : 'text-muted-foreground'}
							>
								<span class="font-medium">{caption.role === 'user' ? 'You' : 'Helper'}:</span>
								{caption.text}
							</p>
						{/each}
					</div>
				{/if}
			</div>
		{/if}
		<div bind:this={scroller} class="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto">
			{#each feed.messages as message (message.id)}
				{#if message.role === 'user'}
					<div
						data-testid="side-learner-message"
						class="group/revert ml-auto flex w-fit max-w-[85%] flex-col items-end gap-1.5 outline-none"
						tabindex="-1"
					>
						<MessageImages images={message.images ?? []} />
						{#if (message.quotes?.length ?? 0) > 0 || message.text.trim() || !message.images?.length}
							<div class="rounded-xl bg-muted px-3 py-2 text-sm [overflow-wrap:anywhere]">
								{#each message.quotes ?? [] as quote, index (index)}<blockquote
										class="line-clamp-3 border-l-2 border-border pl-2 text-xs text-muted-foreground italic"
									>
										{quote}
									</blockquote>{/each}
								{#if message.text.trim() || !message.images?.length}
									<LearnerMarkdown content={message.text} class="font-medium" />
								{/if}
							</div>
						{/if}
						<RevertButton
							action="this side question"
							onrevert={() => {
								if (feed.threadId && message.id)
									reverting = { threadId: feed.threadId, exchangeId: message.id };
							}}
						/>
					</div>
				{:else}
					<div data-testid="side-helper-message" class="flex flex-col gap-1.5">
						<AssistantMessage content={message.text} streaming={false} />
						{#if message.stopped}<span class="text-xs text-muted-foreground">Stopped</span>{/if}
						{#if message.error}<span role="alert" class="text-xs text-destructive">
								{message.error}
							</span>{/if}
					</div>
				{/if}
				{#each jobsByQuestion.get(message.id) ?? [] as job (job.id)}
					{@const result = sideJobMarker(job)}
					{#if result}
						<div data-testid="side-job-result">
							<MarkerCard
								entry={result}
								lesson={demos}
								inverted={inverted[job.id!] ?? false}
								oninvert={(value) => (inverted[job.id!] = value)}
								preview
							/>
						</div>
					{:else}
						<p class="text-xs text-muted-foreground" data-testid="side-job-status">
							{workerLabel[job.kind]} · {job.status === 'running'
								? job.activity
								: (job.error ?? job.activity)}
						</p>
					{/if}
				{/each}
			{/each}
			{#if feed.answering}
				<div data-testid="side-streaming-answer">
					{#if feed.streamText}
						<AssistantMessage content={feed.streamText} />
					{:else}
						<p class="flex shimmer items-center gap-2 text-sm text-muted-foreground">
							<LoaderCircle class="size-3 animate-spin" aria-hidden="true" />
							Answering
						</p>
					{/if}
				</div>
			{/if}
			{#if feed.error}<p role="alert" class="text-xs text-destructive">{feed.error}</p>{/if}
			{#if feed.canRetryAnswer}
				<button
					type="button"
					class="min-h-8 self-start rounded-md px-2 text-[13px] text-muted-foreground hover:bg-accent hover:text-foreground"
					onclick={() => void feed.retry()}
				>
					Retry answer
				</button>
			{/if}
		</div>
		<div class="flex shrink-0 flex-col gap-1.5">
			{#if feed.offCurrent}
				<button
					type="button"
					data-testid="side-current-step"
					class="flex min-h-8 items-center gap-1.5 self-start rounded-md px-2 text-[13px] text-muted-foreground hover:bg-accent hover:text-foreground"
					onclick={() => feed.goToCurrentStep()}
				>
					Go to current step <ArrowRight aria-hidden="true" class="size-3.5" />
				</button>
			{/if}
			{#if feed.pendingQuote}<blockquote
					data-testid="side-pending-quote"
					class="line-clamp-3 border-l-2 border-border pl-2 text-xs text-muted-foreground italic"
				>
					{feed.pendingQuote}
				</blockquote>{/if}
			<InputGroup.Root
				class="rounded-xl border-input bg-card p-2 shadow-none focus-within:border-ring/70 has-[[data-slot=input-group-control]:focus-visible]:border-ring/70 has-[[data-slot=input-group-control]:focus-visible]:ring-0 dark:bg-card"
				onpaste={(event) => pasteImages(event, attach, (message) => (images.notice = message))}
				ondragover={dragOverFiles}
				ondrop={(event) => dropFiles(event, attach)}
			>
				<PendingImages {images} {acceptsImages} />
				<MarkdownInput
					bind:this={input}
					value={feed.draft}
					oninput={(text) => feed.setDraft(text)}
					onkeydown={keydown}
					aria-label="Side question"
					data-testid="side-thread-input"
					maxlength={SIDE_QUESTION_MAX_CHARS}
					placeholder={placeholder(feed.pendingQuote !== undefined, feed.messages.length)}
					class="max-h-60 min-h-10"
				/>
				<InputGroup.Addon align="block-end" class="justify-end">
					<input
						bind:this={imageInput}
						type="file"
						accept="image/*"
						multiple
						hidden
						data-testid="side-chat-image-input"
						onchange={(event) => {
							attach([...(event.currentTarget.files ?? [])]);
							event.currentTarget.value = '';
						}}
					/>
					<InputGroup.Button
						data-testid="side-chat-attach-image"
						aria-label="Attach image"
						size="icon-sm"
						class="mr-auto"
						onclick={() => (acceptsImages ? imageInput?.click() : images.add([], false))}
					>
						<Paperclip class="size-4" />
					</InputGroup.Button>
					{#if feed.answering}<InputGroup.Button
							aria-label="Stop side answer"
							size="icon-sm"
							class="text-destructive hover:text-destructive"
							onclick={() => void feed.stop()}
						>
							<Square class="size-4" />
						</InputGroup.Button>
					{:else}<InputGroup.Button
							aria-label="Send side question"
							variant="default"
							size="icon-sm"
							disabled={!canSend}
							onclick={() => void send()}
						>
							<ArrowUp class="size-4" />
						</InputGroup.Button>{/if}
				</InputGroup.Addon>
			</InputGroup.Root>
		</div>
	{/if}
</section>

{#if reverting}
	{@const { threadId, exchangeId } = reverting}
	<RevertDialog
		unsent={feed.unsentLosses(threadId)}
		preview={() => feed.previewRevert(threadId, exchangeId)}
		revert={(version, requestId) => feed.revert(threadId, exchangeId, version, requestId)}
		onclose={async (reverted) => {
			reverting = undefined;
			await tick();
			if (reverted) feed.requestFocus();
		}}
	/>
{/if}
