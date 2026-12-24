import type { Entry, ToolCallPart, ToolResult } from '#lib/api/client.js';
import { parseJson } from '#lib/questions/question-core.js';
import { asObject } from '#lib/questions/question-input.js';
import { CONCLUDE_TOOL, PROBLEM_TOOL, thinkingActionOf } from './state.js';

export type TargetStatus = 'untested' | 'solid' | 'shaky' | 'missed';
export type ProblemMode = 'recall' | 'discrimination' | 'composition';
export type Rung = 'R0' | 'R1' | 'R2' | 'R3' | 'R4' | 'R5';

export interface TargetPracticeState {
	id: string;
	name: string;
	status: TargetStatus;
	modesTested: ProblemMode[];
	attempts: number;
	highestRung: Rung | null;
	needsRetest: boolean;
}

export interface PracticeRetestItem {
	problemCallId: string;
	statement: string;
	topic: string | null;
	targets: string[];
	targetNames: string[];
}

export interface ActivePracticeCounters {
	toolCallId: string;
	attempts: number;
	hints: number;
}

export interface PracticeLedger {
	problemsAttempted: number;
	problemsSolved: number;
	problemsWithHints: number;
	problemsRevealed: number;
	problemsVoided: number;
	targets: TargetPracticeState[];
	retestQueue: PracticeRetestItem[];
	activeProblem: ActivePracticeCounters | null;
}

interface ProblemMeta {
	toolCallId: string;
	statement: string;
	topic: string | null;
	mode: ProblemMode | null;
	targets: string[];
}

const RUNG_RANK: Record<string, number> = {
	R0: 0,
	R1: 1,
	R2: 2,
	R3: 3,
	R4: 4,
	R5: 5
};

const VALID_MODES = new Set<string>(['recall', 'discrimination', 'composition']);

export const MODE_ABBR: Record<ProblemMode, string> = {
	recall: 'R',
	discrimination: 'D',
	composition: 'C'
};

function cleanStrings(raw: unknown): string[] {
	if (!Array.isArray(raw)) return [];
	const seen: string[] = [];
	for (const item of raw) {
		if (typeof item === 'string' && item.trim() && !seen.includes(item)) {
			seen.push(item);
		}
	}
	return seen;
}

function subtractRetests(
	queue: PracticeRetestItem[],
	targets: string[],
	topic: string | null,
	problemCallId: string
): PracticeRetestItem[] {
	if (targets.length === 0) {
		if (topic) {
			const key = topic.trim().toLowerCase();
			return queue.filter(
				(item) => item.targets.length > 0 || (item.topic ?? '').trim().toLowerCase() !== key
			);
		}
		return queue.filter((item) => item.problemCallId !== problemCallId);
	}
	const solved = new Set(targets);
	const remaining: PracticeRetestItem[] = [];
	for (const item of queue) {
		if (item.targets.length === 0) {
			remaining.push(item);
			continue;
		}
		const keptTargets: string[] = [];
		const keptNames: string[] = [];
		for (let i = 0; i < item.targets.length; i++) {
			const id = item.targets[i]!;
			if (!solved.has(id)) {
				keptTargets.push(id);
				keptNames.push(item.targetNames[i] ?? id);
			}
		}
		if (keptTargets.length > 0) {
			remaining.push({ ...item, targets: keptTargets, targetNames: keptNames });
		}
	}
	return remaining;
}

function seedTargets(
	details: unknown,
	byId: Map<string, TargetPracticeState>,
	order: TargetPracticeState[]
): void {
	const raw = asObject(details)?.propositions;
	if (!Array.isArray(raw)) return;
	for (const item of raw) {
		const obj = asObject(item);
		const id = typeof obj?.id === 'string' ? obj.id : '';
		if (!id || byId.has(id)) continue;
		const name = typeof obj?.name === 'string' && obj.name.trim() ? obj.name : id;
		const state: TargetPracticeState = {
			id,
			name,
			status: 'untested',
			modesTested: [],
			attempts: 0,
			highestRung: null,
			needsRetest: false
		};
		byId.set(id, state);
		order.push(state);
	}
}

function ensureTarget(
	id: string,
	byId: Map<string, TargetPracticeState>,
	order: TargetPracticeState[]
): TargetPracticeState {
	const existing = byId.get(id);
	if (existing) return existing;
	const created: TargetPracticeState = {
		id,
		name: id,
		status: 'untested',
		modesTested: [],
		attempts: 0,
		highestRung: null,
		needsRetest: false
	};
	byId.set(id, created);
	order.push(created);
	return created;
}

function pushRetest(
	ledger: PracticeLedger,
	meta: ProblemMeta,
	byId: Map<string, TargetPracticeState>
): void {
	ledger.retestQueue = subtractRetests(
		ledger.retestQueue,
		meta.targets,
		meta.topic,
		meta.toolCallId
	);
	ledger.retestQueue.push({
		problemCallId: meta.toolCallId,
		statement: meta.statement,
		topic: meta.topic,
		targets: [...meta.targets],
		targetNames: meta.targets.map((id) => byId.get(id)?.name ?? id)
	});
}

function recordOutcome(
	ledger: PracticeLedger,
	meta: ProblemMeta | null,
	outcome: string,
	rung: Rung | null,
	retest: boolean,
	byId: Map<string, TargetPracticeState>
): void {
	if (outcome === 'voided') {
		ledger.problemsVoided += 1;
		if (retest && meta) pushRetest(ledger, meta, byId);
		return;
	}

	ledger.problemsAttempted += 1;
	if (outcome === 'solved') ledger.problemsSolved += 1;
	else if (outcome === 'solvedWithHints') ledger.problemsWithHints += 1;
	else if (outcome === 'surrendered' || outcome === 'movedOn' || outcome === 'dismissed') {
		ledger.problemsRevealed += 1;
	}

	if (!meta) return;
	const needsRetest =
		retest || outcome === 'surrendered' || outcome === 'movedOn' || outcome === 'dismissed';
	for (const targetId of meta.targets) {
		const state = ensureTarget(targetId, byId, ledger.targets);
		state.attempts += 1;
		if (meta.mode && !state.modesTested.includes(meta.mode)) {
			state.modesTested.push(meta.mode);
		}
		if (
			rung &&
			(!state.highestRung || (RUNG_RANK[rung] ?? -1) > (RUNG_RANK[state.highestRung] ?? -1))
		) {
			state.highestRung = rung;
		}
		if (outcome === 'solved' && !retest) {
			state.status = 'solid';
			state.needsRetest = false;
		} else if (outcome === 'solvedWithHints' || outcome === 'solved') {
			state.status = 'shaky';
			state.needsRetest = needsRetest;
		} else if (outcome === 'surrendered' || outcome === 'movedOn' || outcome === 'dismissed') {
			state.status = 'missed';
			state.needsRetest = true;
		}
	}

	if (outcome === 'solved' && !retest) {
		ledger.retestQueue = subtractRetests(
			ledger.retestQueue,
			meta.targets,
			meta.topic,
			meta.toolCallId
		);
	} else if (needsRetest) {
		pushRetest(ledger, meta, byId);
	}
}

/** Fold the full session history into compaction-proof practice progress and retest state. */
export function foldPracticeLedger(entries: Entry[]): PracticeLedger {
	const cleanResults = new Map<string, ToolResult>();
	for (const entry of entries) {
		if (entry.kind === 'tool_result' && !entry.is_error) {
			cleanResults.set(entry.tool_call_id, entry);
		}
	}
	const ledger: PracticeLedger = {
		problemsAttempted: 0,
		problemsSolved: 0,
		problemsWithHints: 0,
		problemsRevealed: 0,
		problemsVoided: 0,
		targets: [],
		retestQueue: [],
		activeProblem: null
	};
	const byId = new Map<string, TargetPracticeState>();
	const dismissedProblemIds = new Set<string>();
	let activeMeta: ProblemMeta | null = null;

	for (const entry of entries) {
		if (entry.kind === 'marker') {
			if (entry.marker_type === 'graph-context') {
				seedTargets(entry.details, byId, ledger.targets);
			} else if (entry.marker_type === 'problem-dismissed') {
				if (activeMeta) {
					dismissedProblemIds.add(activeMeta.toolCallId);
					recordOutcome(ledger, activeMeta, 'dismissed', null, false, byId);
				} else {
					const problemCallId = asObject(entry.details)?.problem_call_id;
					if (typeof problemCallId === 'string' && problemCallId) {
						dismissedProblemIds.add(problemCallId);
					}
				}
				ledger.activeProblem = null;
				activeMeta = null;
			} else if (entry.marker_type === 'practice-thinking' && ledger.activeProblem) {
				const targetCall = asObject(entry.details)?.problem_call_id;
				if (
					typeof targetCall === 'string' &&
					targetCall &&
					targetCall !== ledger.activeProblem.toolCallId
				) {
					continue;
				}
				const action = thinkingActionOf(entry.details) ?? 'submit';
				if (action === 'hint') ledger.activeProblem.hints += 1;
				else if (action === 'submit') ledger.activeProblem.attempts += 1;
			}
			continue;
		}
		if (entry.kind !== 'assistant') continue;
		for (const part of entry.parts) {
			if (part.type !== 'tool_call') continue;
			const toolResult = cleanResults.get((part as ToolCallPart).tool_call_id);
			if (!toolResult) continue;
			const args = asObject(parseJson(part.arguments)) ?? {};
			if (part.tool_name === PROBLEM_TOOL) {
				const statement = typeof args.statement === 'string' ? args.statement.trim() : '';
				const topic =
					typeof args.topic === 'string' && args.topic.trim() ? args.topic.trim() : null;
				const mode =
					typeof args.mode === 'string' && VALID_MODES.has(args.mode)
						? (args.mode as ProblemMode)
						: null;
				activeMeta = {
					toolCallId: part.tool_call_id,
					statement,
					topic,
					mode,
					targets: cleanStrings(args.target)
				};
				ledger.activeProblem = { toolCallId: part.tool_call_id, attempts: 0, hints: 0 };
				continue;
			}
			if (part.tool_name !== CONCLUDE_TOOL) continue;

			const outcome = typeof args.outcome === 'string' ? args.outcome : '';
			const dismissedId = asObject(toolResult.details)?.problem_call_id;
			if (
				outcome === 'dismissed' &&
				typeof dismissedId === 'string' &&
				dismissedProblemIds.has(dismissedId)
			) {
				ledger.activeProblem = null;
				activeMeta = null;
				continue;
			}

			const rung =
				typeof args.rung === 'string' && args.rung in RUNG_RANK ? (args.rung as Rung) : null;
			const retest = args.retest === true;
			const meta = activeMeta;
			ledger.activeProblem = null;
			activeMeta = null;

			recordOutcome(ledger, meta, outcome, rung, retest, byId);
		}
	}

	const queuedTargets = new Set(ledger.retestQueue.flatMap((item) => item.targets));
	for (const target of ledger.targets) {
		target.needsRetest = queuedTargets.has(target.id);
	}
	return ledger;
}
