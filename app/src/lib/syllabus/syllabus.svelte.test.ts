import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import SyllabusProposalCard from '#lib/chat/syllabus-proposal-card.svelte';
import { readOpening } from '#lib/session/opening.js';
import { responseProse } from '#lib/teaching/response-prose.js';
import BlockDetail from './block-detail.svelte';
import ConceptPickerDialog from './concept-picker-dialog.svelte';
import SyllabusDag from './syllabus-dag.svelte';
import SyllabusList from './syllabus-list.svelte';
import SyllabusMetaDialog from './syllabus-meta-dialog.svelte';
import { SyllabusState } from './syllabus-state.svelte.js';

const { goto } = vi.hoisted(() => ({ goto: vi.fn() }));
vi.mock('$app/navigation', () => ({ goto }));
vi.mock('#lib/session/opening.js', async (original) => ({
	...(await original<typeof import('#lib/session/opening.js')>()),
	modelsReady: vi.fn().mockResolvedValue(true)
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getFolderSyllabus: vi.fn().mockResolvedValue(null),
	getSourceDirectory: vi.fn().mockRejectedValue(new Error('Unavailable')),
	launchSyllabusBlock: vi.fn(),
	checkSyllabusCoverage: vi.fn(),
	applySyllabusProposal: vi.fn(),
	dismissSyllabusProposal: vi.fn()
}));

const sampleBlocks: api.SyllabusBlockView[] = [
	{
		id: 'b1',
		title: 'DWH Architecture',
		sources: 'dwh Ch.1–2 · Ex 1',
		priority: 'high',
		target_date: '2026-07-10',
		notes: 'Review **OLAP** cubes.',
		objectives: ['Compare OLTP and OLAP', 'Explain star schema'],
		optional: false,
		depends_on: [],
		status: 'not_started',
		session_ids: ['s1'],
		concept_ids: ['c_manual'],
		derived_concept_ids: ['c_derived'],
		resolved_concepts: [
			{
				id: 'c_derived',
				name: 'OLAP Cube',
				statement: 'Multidimensional array of measures.',
				source: 'session'
			},
			{
				id: 'c_manual',
				name: 'Star Schema',
				statement: 'Central fact table linked to denormalized dimensions.',
				source: 'manual'
			}
		],
		resolved_sessions: [
			{
				id: 's1',
				title: 'Intro to DWH',
				kind: 'teach',
				updated_at: '2026-07-01T10:00:00Z'
			}
		]
	},
	{
		id: 'b2',
		title: 'ETL Pipelines',
		sources: 'dwh Ch.3',
		priority: 'medium',
		optional: true,
		depends_on: ['b1'],
		status: 'done',
		objectives: [],
		session_ids: [],
		concept_ids: [],
		derived_concept_ids: [],
		resolved_concepts: [],
		resolved_sessions: []
	}
];

beforeEach(() => vi.clearAllMocks());

test('syllabus_dag_renders_nodes_and_selects_on_click', async () => {
	const onselect = vi.fn();
	const screen = await render(SyllabusDag, {
		blocks: sampleBlocks,
		selectedId: 'b1',
		onselect
	});
	const node = screen.getByTestId('syllabus-dag-node-b2');
	await expect.element(node).toBeVisible();
	await expect.element(node).toHaveAttribute('data-optional', 'true');
	await expect.element(node).toHaveAttribute('data-status', 'done');
	await node.click();
	expect(onselect).toHaveBeenCalledWith('b2');
});

test('syllabus_list_shows_topological_order_and_selects_block', async () => {
	const onselect = vi.fn();
	const screen = await render(SyllabusList, {
		blocks: [sampleBlocks[1], sampleBlocks[0]],
		selectedId: 'b1',
		onselect
	});
	const items = screen.getByTestId('syllabus-list').getByRole('button');
	await expect.element(items.nth(0).getByText('DWH Architecture')).toBeVisible();
	await expect.element(items.nth(0).getByText('dwh Ch.1–2 · Ex 1')).toBeVisible();
	await expect.element(items.nth(1).getByText('ETL Pipelines')).toBeVisible();
	await items.nth(1).click();
	expect(onselect).toHaveBeenCalledWith('b2');
});

test('block_detail_handles_status_notes_concepts_and_coverage_learn_this', async () => {
	const onstatus = vi.fn().mockResolvedValue(true);
	const onlaunch = vi.fn();
	const onunlinkconcept = vi.fn().mockResolvedValue(true);
	const screen = await render(BlockDetail, {
		block: sampleBlocks[0],
		blockCoverage: {
			block_id: 'b1',
			status: 'partial',
			reason: 'Missing star schema details.',
			objectives: [
				{ objective: 'Compare OLTP and OLAP', status: 'covered', reason: 'Strong notes.' },
				{ objective: 'Explain star schema', status: 'missing', reason: 'Not extracted yet.' }
			]
		},
		busy: false,
		onstatus,
		onedit: vi.fn(),
		ondelete: vi.fn(),
		onlaunch,
		onunlinksession: vi.fn().mockResolvedValue(true),
		onunlinkconcept,
		onopenconceptpicker: vi.fn(),
		onopensessionpicker: vi.fn()
	});
	await expect
		.element(screen.getByTestId('block-detail-title'))
		.toHaveTextContent('DWH Architecture');
	await expect
		.element(screen.getByTestId('block-concept-source-c_derived'))
		.toHaveTextContent('From session');
	await expect
		.element(screen.getByTestId('block-concept-source-c_manual'))
		.toHaveTextContent('Manual');
	await expect
		.element(screen.getByTestId('block-coverage-summary').getByText('Missing star schema details.'))
		.toBeVisible();
	await screen.getByTestId('block-status-trigger').click();
	await screen.getByTestId('block-status-done').click();
	expect(onstatus).toHaveBeenCalledWith('done');
	await screen.getByTestId('objective-learn-this').click();
	expect(onlaunch).toHaveBeenCalledWith('teach', 'Explain star schema');
	await expect
		.element(screen.getByTestId('block-session-link-s1'))
		.toHaveAttribute('href', '/session/s1');
	await screen.getByTestId('block-unlink-concept-c_manual').click();
	expect(onunlinkconcept).toHaveBeenCalledWith('c_manual');
});

test('a_targeted_launch_stashes_the_warning_and_manual_coverage_can_retry', async () => {
	const syllabus: api.FolderSyllabusView = {
		folder_id: 'f1',
		folder_name: 'Data Warehousing',
		title: 'DWH Study Plan',
		teaching_style: 'first_principles',
		blocks: sampleBlocks,
		coverage_stale: true,
		updated_at: '2026-07-01T10:00:00Z'
	};
	const result = {
		session_id: 'targeted-session',
		title: sampleBlocks[0].title,
		kind: 'teach' as const,
		opening_prompt: 'Explain star schema',
		coverage_warning: 'Coverage could not be checked. Try Check coverage again.',
		syllabus
	};
	const refreshed = { ...syllabus, coverage_stale: false };
	vi.mocked(api.getFolderSyllabus).mockResolvedValue(syllabus);
	vi.mocked(api.launchSyllabusBlock).mockResolvedValue(result);
	vi.mocked(api.checkSyllabusCoverage).mockResolvedValue(refreshed);
	const state = new SyllabusState('f1');
	try {
		await state.launch('b1', 'teach', 'Explain star schema');
		expect(api.launchSyllabusBlock).toHaveBeenCalledWith('f1', 'b1', {
			kind: 'teach',
			objective: 'Explain star schema'
		});
		expect(readOpening(result.session_id)).toEqual({
			text: result.opening_prompt,
			attempted: false,
			notice: result.coverage_warning
		});
		expect(goto).toHaveBeenCalledWith('/session/targeted-session');
		expect(state.actionError).toBe('');
		expect(api.checkSyllabusCoverage).not.toHaveBeenCalled();

		vi.mocked(api.getFolderSyllabus).mockResolvedValue(refreshed);
		await state.checkCoverage();
		expect(api.checkSyllabusCoverage).toHaveBeenCalledExactlyOnceWith('f1');
		expect(state.syllabus?.coverage_stale).toBe(false);

		vi.mocked(api.launchSyllabusBlock).mockImplementationOnce(async () => {
			state.selectFolder('f2');
			return { ...result, session_id: 'opened-later' };
		});
		await state.launch('b1', 'teach', 'Explain star schema');
		expect(readOpening('opened-later')).toEqual(readOpening(result.session_id));
		expect(goto).toHaveBeenCalledTimes(1);
	} finally {
		state.dispose();
		sessionStorage.removeItem('verstehen.opening.targeted-session');
		sessionStorage.removeItem('verstehen.opening.opened-later');
	}
});

test('concept_picker_scopes_to_folder_sessions_and_toggles_all_graph_concepts', async () => {
	const onlink = vi.fn().mockResolvedValue(undefined);
	const nodes: api.GraphNode[] = [
		{
			id: 'n_folder',
			name: 'Folder Concept',
			statement: 'From this folder.',
			provenance: [{ session_id: 's1', message_id: 'm1' }]
		},
		{
			id: 'n_other',
			name: 'External Concept',
			statement: 'From another folder.',
			provenance: [{ session_id: 's9', message_id: 'm2' }]
		}
	];
	const screen = await render(ConceptPickerDialog, {
		nodes,
		folderSessionIds: new Set(['s1']),
		manualIds: new Set<string>(),
		derivedIds: new Set<string>(),
		onlink,
		onclose: vi.fn()
	});
	await expect.element(screen.getByTestId('concept-picker-option-n_folder')).toBeVisible();
	await expect.element(screen.getByTestId('concept-picker-option-n_other')).not.toBeInTheDocument();
	await screen.getByTestId('concept-picker-show-all').click();
	await expect.element(screen.getByTestId('concept-picker-option-n_other')).toBeVisible();
	await screen.getByTestId('concept-picker-option-n_other').click();
	expect(onlink).toHaveBeenCalledWith('n_other');
});

test('syllabus_proposal_card_applies_and_shows_open_link', async () => {
	vi.mocked(api.applySyllabusProposal).mockResolvedValue({
		tool_call_id: 'tc_syl',
		items: [{ id: 'syllabus', status: 'applied' }]
	});
	const result: api.ToolResult = {
		kind: 'tool_result',
		entry_id: 'r1',
		tool_call_id: 'tc_syl',
		tool_name: 'propose_syllabus',
		text: 'Shown',
		is_error: false,
		details: {
			folder_id: 'f1',
			folder_name: 'Data Warehousing',
			title: 'DWH Study Plan',
			exam_date: '2026-07-15',
			is_update: true,
			added_ids: ['b2'],
			updated_ids: ['b1'],
			removed_ids: [],
			unchanged_ids: [],
			blocks: [
				{ id: 'b1', title: 'DWH Arch', sources: 'Ch.1', priority: 'high', depends_on: [] },
				{ id: 'b2', title: 'ETL', optional: true, depends_on: ['b1'] }
			]
		}
	};
	const screen = await render(SyllabusProposalCard, { result, sessionId: 'chat-1' });
	await expect
		.element(screen.getByTestId('syllabus-proposal-folder'))
		.toHaveTextContent('Data Warehousing');
	await expect
		.element(screen.getByTestId('syllabus-proposal-block').nth(0).getByText('Updated'))
		.toBeVisible();
	await expect
		.element(screen.getByTestId('syllabus-proposal-block').nth(1).getByText('New'))
		.toBeVisible();
	await screen.getByRole('button', { name: 'Apply', exact: true }).click();
	expect(api.applySyllabusProposal).toHaveBeenCalledWith('chat-1', 'tc_syl');
	await expect
		.element(screen.getByTestId('syllabus-proposal-outcome'))
		.toHaveTextContent('Applied');
	await expect
		.element(screen.getByTestId('syllabus-proposal-open'))
		.toHaveAttribute('href', '/folder/f1/syllabus');
});

test('syllabus_proposal_card_dismiss_and_response_prose_pairing', async () => {
	vi.mocked(api.dismissSyllabusProposal).mockResolvedValue({
		tool_call_id: 'tc_syl',
		items: [{ id: 'syllabus', status: 'dismissed' }]
	});
	const result: api.ToolResult = {
		kind: 'tool_result',
		entry_id: 'r1',
		tool_call_id: 'tc_syl',
		tool_name: 'propose_syllabus',
		text: 'Shown',
		is_error: false,
		details: {
			folder_id: 'f1',
			folder_name: 'Data Warehousing',
			title: 'DWH Study Plan',
			is_update: false,
			blocks: [{ id: 'b1', title: 'DWH Arch' }]
		}
	};
	const screen = await render(SyllabusProposalCard, { result, sessionId: 'chat-1' });
	await screen.getByRole('button', { name: 'Dismiss', exact: true }).click();
	expect(api.dismissSyllabusProposal).toHaveBeenCalledWith('chat-1', 'tc_syl');
	await expect
		.element(screen.getByTestId('syllabus-proposal-outcome'))
		.toHaveTextContent('Dismissed');

	const assistant: Extract<api.Entry, { kind: 'assistant' }> = {
		kind: 'assistant',
		entry_id: 'a1',
		stop_reason: 'stop',
		parts: [
			{ type: 'tool_call', tool_call_id: 'tc_syl', tool_name: 'propose_syllabus', arguments: {} },
			{
				type: 'tool_call',
				tool_call_id: 'tc_done',
				tool_name: 'mark_syllabus_block_done',
				arguments: {}
			}
		]
	};
	const doneResult: api.ToolResult = {
		kind: 'tool_result',
		entry_id: 'r2',
		tool_call_id: 'tc_done',
		tool_name: 'mark_syllabus_block_done',
		text: 'Marked done',
		is_error: false
	};
	expect(
		responseProse(
			assistant,
			new Map([
				['tc_syl', result],
				['tc_done', doneResult]
			]),
			false
		)
	).toEqual([
		{ kind: 'syllabus-proposal', result },
		{ kind: 'syllabus-done', result: doneResult }
	]);
});

test('syllabus_proposal_card_shows_problem_first_badge_only_when_set', async () => {
	const baseDetails = {
		folder_id: 'f1',
		folder_name: 'Physics',
		title: 'Optics Exam Prep',
		is_update: false,
		blocks: [{ id: 'b1', title: 'Thin Lenses' }]
	};
	const firstScreen = await render(SyllabusProposalCard, {
		result: {
			kind: 'tool_result',
			entry_id: 'r1',
			tool_call_id: 'tc_fp',
			tool_name: 'propose_syllabus',
			text: 'Shown',
			is_error: false,
			details: { ...baseDetails, teaching_style: 'first_principles' }
		},
		sessionId: 'chat-1'
	});
	await expect
		.element(firstScreen.getByTestId('syllabus-proposal-teaching-style'))
		.not.toBeInTheDocument();

	const pfScreen = await render(SyllabusProposalCard, {
		result: {
			kind: 'tool_result',
			entry_id: 'r2',
			tool_call_id: 'tc_pf',
			tool_name: 'propose_syllabus',
			text: 'Shown',
			is_error: false,
			details: { ...baseDetails, teaching_style: 'problem_first' }
		},
		sessionId: 'chat-1'
	});
	await expect
		.element(pfScreen.getByTestId('syllabus-proposal-teaching-style'))
		.toHaveTextContent('Problem-first');
});

test('syllabus_meta_dialog_saves_selected_teaching_style', async () => {
	const onsave = vi.fn().mockResolvedValue(true);
	const onclose = vi.fn();
	const screen = await render(SyllabusMetaDialog, {
		mode: 'edit',
		initialTitle: 'Optics',
		initialTeachingStyle: 'first_principles',
		onsave,
		onclose
	});
	await expect
		.element(screen.getByTestId('syllabus-meta-style-first_principles'))
		.toHaveAttribute('aria-pressed', 'true');
	await screen.getByTestId('syllabus-meta-style-problem_first').click();
	await expect
		.element(screen.getByTestId('syllabus-meta-style-problem_first'))
		.toHaveAttribute('aria-pressed', 'true');
	await screen.getByTestId('syllabus-meta-save').click();
	expect(onsave).toHaveBeenCalledWith({
		title: 'Optics',
		description: null,
		exam_date: null,
		teaching_style: 'problem_first'
	});
});
