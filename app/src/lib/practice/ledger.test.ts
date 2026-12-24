import { expect, test } from 'vitest';
import type { Entry } from '#lib/api/client.js';
import { foldPracticeLedger } from './ledger.js';
import { ack, call } from './practice-fixtures.js';

const graphContext = (propositions: { id: string; name: string; statement: string }[]): Entry => ({
	kind: 'marker',
	marker_type: 'graph-context',
	content: '[Session context]',
	display: true,
	details: { propositions }
});

const pose = (id: string, statement: string, extra: Record<string, unknown> = {}): Entry[] => [
	call(id, 'problem', { statement, mode: 'recall', modelSolution: 'sol', ...extra }),
	ack(id, 'problem')
];

const conclude = (id: string, outcome: string, extra: Record<string, unknown> = {}): Entry[] => [
	call(id, 'conclude', {
		outcome,
		verdict: 'v',
		rung: null,
		missClass: null,
		retest: false,
		...extra
	}),
	ack(id, 'conclude')
];

test('folds_outcomes_targets_and_retest_queue_with_python_parity', () => {
	const entries: Entry[] = [
		graphContext([
			{ id: 'n_power', name: 'Power rule', statement: 'd/dx x^n' },
			{ id: 'n_chain', name: 'Chain rule', statement: 'd/dx f(g(x))' }
		]),
		...pose('p1', 'Differentiate x^3', { mode: 'recall', target: ['n_power'] }),
		...conclude('c1', 'solvedWithHints', { rung: 'R2', retest: true }),
		...pose('p2', 'Differentiate sin(x^2)', { mode: 'composition', target: ['n_chain'] }),
		...conclude('c2', 'surrendered', { rung: 'R4', missClass: 'structural', retest: true }),
		...pose('p3', 'Differentiate x^5', { mode: 'discrimination', target: ['n_power'] }),
		...conclude('c3', 'solved')
	];
	const ledger = foldPracticeLedger(entries);
	expect(ledger.problemsAttempted).toBe(3);
	expect(ledger.problemsSolved).toBe(1);
	expect(ledger.problemsWithHints).toBe(1);
	expect(ledger.problemsRevealed).toBe(1);
	expect(ledger.problemsVoided).toBe(0);
	expect(ledger.targets[0]).toMatchObject({
		id: 'n_power',
		status: 'solid',
		attempts: 2,
		modesTested: ['recall', 'discrimination'],
		highestRung: 'R2',
		needsRetest: false
	});
	expect(ledger.targets[1]).toMatchObject({
		id: 'n_chain',
		status: 'missed',
		attempts: 1,
		highestRung: 'R4',
		needsRetest: true
	});
	expect(ledger.retestQueue).toHaveLength(1);
	expect(ledger.retestQueue[0]?.targetNames).toEqual(['Chain rule']);
});

test('excludes_voided_from_attempts_and_tracks_active_counters_ignoring_ask', () => {
	const entries: Entry[] = [
		...pose('p1', 'Hard problem', { topic: 'Integrals' }),
		...conclude('c1', 'voided', { retest: false }),
		...pose('p2', '2+2', { topic: 'Arithmetic' }),
		{
			kind: 'marker',
			marker_type: 'practice-thinking',
			content: '[CLARIFYING QUESTION]',
			display: true,
			details: { problem_call_id: 'p2', text: 'Base 10?', action: 'ask' }
		},
		{
			kind: 'marker',
			marker_type: 'practice-thinking',
			content: '[HINT REQUEST]',
			display: true,
			details: { problem_call_id: 'p2', text: '', action: 'hint' }
		},
		{
			kind: 'marker',
			marker_type: 'practice-thinking',
			content: 'Your thinking:\n4',
			display: true,
			details: { problem_call_id: 'p2', text: '4' }
		}
	];
	const ledger = foldPracticeLedger(entries);
	expect(ledger.problemsAttempted).toBe(0);
	expect(ledger.problemsVoided).toBe(1);
	expect(ledger.retestQueue).toHaveLength(0);
	expect(ledger.activeProblem).toEqual({ toolCallId: 'p2', attempts: 1, hints: 1 });
});

test('records_dismissed_problem_once_with_synthetic_conclude', () => {
	const entries: Entry[] = [
		graphContext([{ id: 'n_chain', name: 'Chain rule', statement: 'd/dx f(g(x))' }]),
		...pose('p1', 'Differentiate sin(x^2)', { mode: 'composition', target: ['n_chain'] }),
		{
			kind: 'marker',
			marker_type: 'problem-dismissed',
			content: '',
			display: true,
			details: { problem_call_id: 'p1' }
		},
		call('call_conc_p1', 'conclude', { outcome: 'dismissed' }),
		ack('call_conc_p1', 'conclude', { details: { outcome: 'dismissed', problem_call_id: 'p1' } })
	];
	const ledger = foldPracticeLedger(entries);
	expect(ledger.problemsAttempted).toBe(1);
	expect(ledger.problemsRevealed).toBe(1);
	expect(ledger.activeProblem).toBeNull();
	expect(ledger.targets[0]).toMatchObject({
		id: 'n_chain',
		status: 'missed',
		attempts: 1,
		needsRetest: true
	});
	expect(ledger.retestQueue).toHaveLength(1);
	expect(ledger.retestQueue[0]?.targets).toEqual(['n_chain']);
});

test('solving_one_target_keeps_remaining_target_in_retest_queue', () => {
	const entries: Entry[] = [
		graphContext([
			{ id: 'n_a', name: 'Rule A', statement: 'A' },
			{ id: 'n_b', name: 'Rule B', statement: 'B' }
		]),
		...pose('p1', 'Combined A and B', { target: ['n_a', 'n_b'] }),
		...conclude('c1', 'surrendered', { retest: true }),
		...pose('p2', 'Only A', { target: ['n_a'] }),
		...conclude('c2', 'solved')
	];
	const ledger = foldPracticeLedger(entries);
	expect(ledger.retestQueue).toHaveLength(1);
	expect(ledger.retestQueue[0]?.targets).toEqual(['n_b']);
	expect(ledger.retestQueue[0]?.targetNames).toEqual(['Rule B']);
});

test('needs_retest_flag_tracks_remaining_queue_after_hinted_solve', () => {
	const entries: Entry[] = [
		graphContext([{ id: 'n_a', name: 'Rule A', statement: 'A' }]),
		...pose('p1', 'Problem 1 on A', { target: ['n_a'] }),
		...conclude('c1', 'surrendered', { retest: true }),
		...pose('p2', 'Problem 2 on A', { target: ['n_a'] }),
		...conclude('c2', 'solvedWithHints', { rung: 'R2', retest: false })
	];
	const ledger = foldPracticeLedger(entries);
	expect(ledger.retestQueue).toHaveLength(1);
	expect(ledger.targets[0]?.needsRetest).toBe(true);
});
