<script lang="ts">
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import {
		BookOpen,
		CheckCircle2,
		Dumbbell,
		LoaderCircle,
		MessageSquare,
		RotateCcw
	} from '@lucide/svelte';
	import {
		ApiError,
		createSession,
		getGraph,
		type GraphContext,
		type SessionKind
	} from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import SetupDialog from '#lib/components/setup-dialog.svelte';
	import { parseJson } from '#lib/questions/question-core.js';
	import { asObject } from '#lib/questions/question-input.js';
	import {
		launchFailure,
		modelsReady,
		needsModelSetup,
		stashOpening
	} from '#lib/session/opening.js';
	import { sessionKindFilter } from '#lib/session/session-kind-filter.svelte.js';
	import type { PracticeGraphMeta } from './state.js';

	interface SummaryItem {
		area: string;
		note: string;
		targets: string[];
	}

	let {
		args,
		toolCallId,
		sessionId,
		sessionTitle,
		folderId,
		graphMeta
	}: {
		args: unknown;
		toolCallId: string;
		sessionId: string;
		sessionTitle?: string;
		folderId?: string | null;
		graphMeta?: PracticeGraphMeta;
	} = $props();

	function parseItems(raw: unknown): SummaryItem[] {
		if (!Array.isArray(raw)) return [];
		return raw.flatMap((entry) => {
			const obj = asObject(entry);
			const area = typeof obj?.area === 'string' ? obj.area.trim() : '';
			const note = typeof obj?.note === 'string' ? obj.note.trim() : '';
			if (!area && !note) return [];
			const targets = Array.isArray(obj?.targets)
				? obj.targets.filter((t): t is string => typeof t === 'string' && t.trim().length > 0)
				: [];
			return [{ area: area || note, note: area ? note : '', targets }];
		});
	}

	const parsed = $derived(asObject(parseJson(args)) ?? {});
	const summary = $derived(typeof parsed.summary === 'string' ? parsed.summary.trim() : '');
	const solid = $derived(parseItems(parsed.solid));
	const needsPractice = $derived(parseItems(parsed.needsPractice));
	const remedialTeach = $derived(parseItems(parsed.remedialTeach));
	const canDebrief = $derived(needsPractice.length > 0 || remedialTeach.length > 0);

	type LaunchKind = 'practice' | 'teach' | 'chat';
	let launching = $state<LaunchKind | null>(null);
	let setup = $state(false);
	let error = $state<string | null>(null);
	const createdByKind: Partial<Record<LaunchKind, { id: string; note: string | null }>> = {};
	const requestIdsByKind: Partial<Record<LaunchKind, { primary: string; fallback: string }>> = {};

	const launchKey = (kind: LaunchKind) =>
		`verstehen.practice-followup.${sessionId}.${toolCallId}.${kind}`;

	function storedIds(kind: LaunchKind): { primary?: unknown; fallback?: unknown } | null {
		try {
			return JSON.parse(sessionStorage.getItem(launchKey(kind)) ?? 'null');
		} catch {
			return null;
		}
	}

	/** Keep launch request ids across remounts so retrying never creates duplicate sessions. */
	function requestIdsFor(kind: LaunchKind): { primary: string; fallback: string } {
		const existing = requestIdsByKind[kind];
		if (existing) return existing;
		const { primary, fallback } = storedIds(kind) ?? {};
		const next =
			typeof primary === 'string' && typeof fallback === 'string'
				? { primary, fallback }
				: { primary: crypto.randomUUID(), fallback: crypto.randomUUID() };
		requestIdsByKind[kind] = next;
		try {
			sessionStorage.setItem(launchKey(kind), JSON.stringify(next));
		} catch {
			return next;
		}
		return next;
	}

	function forgetRequestIds(kind: LaunchKind): void {
		delete requestIdsByKind[kind];
		try {
			sessionStorage.removeItem(launchKey(kind));
		} catch {
			return;
		}
	}

	async function resolvePropositions(items: SummaryItem[]) {
		const targetIds = [...new Set(items.flatMap((item) => item.targets))];
		if (targetIds.length === 0) return [];
		const byId: Record<string, { id: string; name: string; statement: string }> = {};
		for (const prop of graphMeta?.propositions ?? []) {
			byId[prop.id] = prop;
		}
		if (targetIds.some((id) => !(id in byId))) {
			try {
				const graph = await getGraph();
				for (const node of graph.nodes) {
					if (targetIds.includes(node.id) && !(node.id in byId)) {
						byId[node.id] = { id: node.id, name: node.name, statement: node.statement };
					}
				}
			} catch {
				// Proceed with opening propositions if the graph snapshot cannot be loaded.
			}
		}
		return targetIds.flatMap((id) => (byId[id] ? [byId[id]] : []));
	}

	function formatList(items: SummaryItem[]): string {
		return items
			.map((item) => (item.note ? `- ${item.area}: ${item.note}` : `- ${item.area}`))
			.join('\n');
	}

	async function graphContextFor(
		items: SummaryItem[],
		kind: LaunchKind
	): Promise<GraphContext | undefined> {
		const propositions = kind === 'chat' ? [] : await resolvePropositions(items);
		const syllabusBlock = graphMeta?.syllabusBlock;
		if (!propositions.length && !syllabusBlock) return undefined;
		return {
			propositions,
			...(syllabusBlock ? { syllabus_block: syllabusBlock } : {})
		};
	}

	async function launchPayload(kind: LaunchKind) {
		const baseTitle = sessionTitle?.trim() || 'Practice session';
		if (kind === 'practice') {
			return {
				title: `Practice again: ${baseTitle}`,
				kind: 'practice' as SessionKind,
				graphContext: await graphContextFor(needsPractice, kind),
				prompt:
					`Let's drill these areas from my previous practice session (${baseTitle}) that need more practice:\n` +
					formatList(needsPractice)
			};
		}
		if (kind === 'teach') {
			return {
				title: `Remedial: ${baseTitle}`,
				kind: 'teach' as SessionKind,
				graphContext: await graphContextFor(remedialTeach, kind),
				prompt:
					`Please teach me these areas from my previous practice session (${baseTitle}) where I had gaps or misconceptions:\n` +
					formatList(remedialTeach)
			};
		}
		const sections: string[] = [];
		if (remedialTeach.length > 0) {
			sections.push(`Needs remedial teaching:\n${formatList(remedialTeach)}`);
		}
		if (needsPractice.length > 0) {
			sections.push(`Needs more practice:\n${formatList(needsPractice)}`);
		}
		return {
			title: `Debrief: ${baseTitle}`,
			kind: 'chat' as SessionKind,
			graphContext: await graphContextFor([], kind),
			prompt:
				`Please inspect my finished Practice session "${baseTitle}" (session_id: ${sessionId}) using read_session and walk me through the missed and remedial items back-and-forth.\n\n` +
				sections.join('\n\n')
		};
	}

	async function createWithFallback(
		kind: LaunchKind,
		payload: Awaited<ReturnType<typeof launchPayload>>,
		ids: { primary: string; fallback: string }
	) {
		const targetFolder = folderId || undefined;
		const create = (folder: string | undefined, requestId: string) =>
			createSession(payload.title, null, payload.graphContext, payload.kind, folder, requestId);
		try {
			return { id: (await create(targetFolder, ids.primary)).id, note: null };
		} catch (cause) {
			if (!(cause instanceof ApiError && cause.status === 400 && targetFolder)) throw cause;
			const { id } = await create(undefined, ids.fallback);
			return { id, note: `${cause.message} Started at the top level instead.` };
		}
	}

	async function launch(kind: LaunchKind) {
		if (launching) return;
		launching = kind;
		error = null;
		try {
			if (!(await modelsReady())) {
				setup = true;
				return;
			}
			const payload = await launchPayload(kind);
			let created = createdByKind[kind];
			if (!created) {
				created = await createWithFallback(kind, payload, requestIdsFor(kind));
				createdByKind[kind] = created;
				sessionKindFilter.created(payload.kind);
			}
			stashOpening(created.id, payload.prompt, false, created.note);
			await goto(resolve('/(lesson)/session/[id]', { id: created.id }));
			forgetRequestIds(kind);
		} catch (cause) {
			if (needsModelSetup(cause)) setup = true;
			else error = launchFailure(cause);
		} finally {
			launching = null;
		}
	}
</script>

<div
	data-testid="practice-summary-card"
	class="space-y-4 rounded-xl border bg-card p-4 text-sm text-card-foreground"
>
	<div class="flex flex-wrap items-center justify-between gap-2 max-md:pe-8">
		<div class="text-xs font-medium tracking-wide text-muted-foreground uppercase">
			Practice recap
		</div>
		{#if canDebrief}
			<Button
				size="sm"
				variant="outline"
				data-testid="practice-debrief-chat"
				disabled={launching !== null}
				onclick={() => void launch('chat')}
			>
				{#if launching === 'chat'}
					<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
				{:else}
					<MessageSquare class="size-3.5" aria-hidden="true" />
				{/if}
				Debrief in Chat
			</Button>
		{/if}
	</div>

	{#if summary}
		<p class="leading-relaxed text-foreground/90">{summary}</p>
	{/if}

	{#if solid.length > 0}
		<section data-testid="practice-summary-solid" class="space-y-1.5">
			<div class="flex items-center gap-1.5 text-xs font-medium text-success">
				<CheckCircle2 class="size-3.5" aria-hidden="true" />
				Solid
			</div>
			<ul class="space-y-1">
				{#each solid as item, i (i)}
					<li class="rounded-lg border border-success/20 bg-success/5 px-3 py-2">
						<div class="font-medium">{item.area}</div>
						{#if item.note}
							<div class="text-xs text-muted-foreground">{item.note}</div>
						{/if}
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	{#if needsPractice.length > 0}
		<section data-testid="practice-summary-needs-practice" class="space-y-2">
			<div class="flex flex-wrap items-center justify-between gap-2 max-md:pe-8">
				<div class="flex items-center gap-1.5 text-xs font-medium text-warning">
					<RotateCcw class="size-3.5" aria-hidden="true" />
					Needs more practice
				</div>
				<Button
					size="xs"
					variant="outline"
					data-testid="practice-again"
					disabled={launching !== null}
					onclick={() => void launch('practice')}
				>
					{#if launching === 'practice'}
						<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
					{:else}
						<Dumbbell class="size-3.5" aria-hidden="true" />
					{/if}
					Practice again
				</Button>
			</div>
			<ul class="space-y-1">
				{#each needsPractice as item, i (i)}
					<li class="rounded-lg border border-warning/20 bg-warning/5 px-3 py-2">
						<div class="font-medium">{item.area}</div>
						{#if item.note}
							<div class="text-xs text-muted-foreground">{item.note}</div>
						{/if}
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	{#if remedialTeach.length > 0}
		<section data-testid="practice-summary-remedial" class="space-y-2">
			<div class="flex flex-wrap items-center justify-between gap-2 max-md:pe-8">
				<div class="flex items-center gap-1.5 text-xs font-medium text-destructive">
					<BookOpen class="size-3.5" aria-hidden="true" />
					Needs remedial teaching
				</div>
				<Button
					size="xs"
					variant="outline"
					data-testid="practice-remedial-teach"
					disabled={launching !== null}
					onclick={() => void launch('teach')}
				>
					{#if launching === 'teach'}
						<LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
					{:else}
						<BookOpen class="size-3.5" aria-hidden="true" />
					{/if}
					Start remedial Teach
				</Button>
			</div>
			<ul class="space-y-1">
				{#each remedialTeach as item, i (i)}
					<li class="rounded-lg border border-destructive/20 bg-destructive/5 px-3 py-2">
						<div class="font-medium">{item.area}</div>
						{#if item.note}
							<div class="text-xs text-muted-foreground">{item.note}</div>
						{/if}
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	{#if error}
		<p role="alert" data-testid="practice-summary-error" class="text-xs text-destructive">
			{error}
		</p>
	{/if}
</div>

{#if setup}
	<SetupDialog onclose={() => (setup = false)} ondone={() => (setup = false)} />
{/if}
