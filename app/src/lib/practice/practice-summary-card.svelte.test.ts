import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { testCatalog } from '#lib/models/test-fixtures.js';
import { readOpening } from '#lib/session/opening.js';
import PracticeSummaryCard from './practice-summary-card.svelte';

const { gotoCalls } = vi.hoisted(() => ({ gotoCalls: vi.fn() }));
vi.mock('$app/navigation', () => ({
	goto: async (...args: unknown[]) => {
		gotoCalls(...args);
	}
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getModels: vi.fn(),
	refreshModels: vi.fn(),
	createSession: vi.fn(),
	getGraph: vi.fn()
}));

const args = {
	summary: 'Solid on power rule, shaky on chain rule, gap on product rule.',
	solid: [{ area: 'Power rule', note: 'Clean recall.', targets: ['n_power'] }],
	needsPractice: [{ area: 'Chain rule', note: 'Needs fresh reps.', targets: ['n_chain'] }],
	remedialTeach: [{ area: 'Product rule', note: 'Forgot second term.', targets: ['n_prod'] }]
};

const graphMeta = {
	propositions: [
		{ id: 'n_power', name: 'Power rule', statement: 'd/dx x^n' },
		{ id: 'n_chain', name: 'Chain rule', statement: 'd/dx f(g(x))' },
		{ id: 'n_prod', name: 'Product rule', statement: 'd/dx fg' }
	],
	syllabusBlock: { folder_id: 'f1', block_id: 'b1' }
};

const emptyGraph = (nodes: api.GraphSnapshot['nodes'] = []): api.GraphSnapshot => ({
	nodes,
	propositions: nodes,
	sessions: {},
	file_sources: {},
	node_sessions: {},
	clusters: [],
	positions: {},
	revision: 0,
	teach_sessions: 0,
	practice_sessions: 0,
	code_sessions: 0,
	chat_sessions: 0
});

beforeEach(() => {
	vi.clearAllMocks();
	sessionStorage.clear();
	models.reset();
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	vi.mocked(api.createSession).mockResolvedValue({ id: 'follow-up-1' });
	vi.mocked(api.getGraph).mockResolvedValue(emptyGraph());
});

test('renders_all_sections_and_launches_practice_teach_and_chat_preserving_folder_and_syllabus', async () => {
	const screen = await render(PracticeSummaryCard, {
		args,
		toolCallId: 'sum1',
		sessionId: 'prac-1',
		sessionTitle: 'Derivatives drill',
		folderId: 'f1',
		graphMeta
	});

	await expect.element(screen.getByTestId('practice-summary-solid')).toBeVisible();
	expect(screen.getByTestId('practice-summary-solid').element().textContent).toContain(
		'Power rule'
	);
	expect(screen.getByTestId('practice-summary-needs-practice').element().textContent).toContain(
		'Chain rule'
	);
	expect(screen.getByTestId('practice-summary-remedial').element().textContent).toContain(
		'Product rule'
	);

	await screen.getByTestId('practice-again').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledTimes(1));
	const practiceCall = vi.mocked(api.createSession).mock.calls[0]!;
	expect(practiceCall[2]).toEqual({
		propositions: [{ id: 'n_chain', name: 'Chain rule', statement: 'd/dx f(g(x))' }],
		syllabus_block: { folder_id: 'f1', block_id: 'b1' }
	});
	expect(practiceCall[3]).toBe('practice');
	expect(practiceCall[4]).toBe('f1');
	expect(readOpening('follow-up-1')?.text).toContain('Chain rule');

	vi.mocked(api.createSession).mockResolvedValueOnce({ id: 'follow-up-2' });
	await screen.getByTestId('practice-remedial-teach').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledTimes(2));
	const teachCall = vi.mocked(api.createSession).mock.calls[1]!;
	expect(teachCall[2]).toEqual({
		propositions: [{ id: 'n_prod', name: 'Product rule', statement: 'd/dx fg' }],
		syllabus_block: { folder_id: 'f1', block_id: 'b1' }
	});
	expect(teachCall[3]).toBe('teach');
	expect(teachCall[4]).toBe('f1');
	expect(readOpening('follow-up-2')?.text).toContain('Product rule');

	vi.mocked(api.createSession).mockResolvedValueOnce({ id: 'follow-up-3' });
	await screen.getByTestId('practice-debrief-chat').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledTimes(3));
	const chatCall = vi.mocked(api.createSession).mock.calls[2]!;
	expect(chatCall[2]).toEqual({
		propositions: [],
		syllabus_block: { folder_id: 'f1', block_id: 'b1' }
	});
	expect(chatCall[3]).toBe('chat');
	expect(chatCall[4]).toBe('f1');
	expect(readOpening('follow-up-3')?.text).toContain('prac-1');
	expect(readOpening('follow-up-3')?.text).toContain('read_session');
});

test('falls_back_to_top_level_when_folder_was_deleted', async () => {
	vi.mocked(api.createSession).mockRejectedValueOnce(
		new api.ApiError(400, 'folder_not_found', 'Folder no longer exists.')
	);
	const screen = await render(PracticeSummaryCard, {
		args,
		toolCallId: 'sum2',
		sessionId: 'prac-2',
		sessionTitle: 'Old folder drill',
		folderId: 'deleted-folder',
		graphMeta: { propositions: [] }
	});
	await screen.getByTestId('practice-again').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledTimes(1));
	const [primary, fallback] = vi.mocked(api.createSession).mock.calls;
	expect(primary?.[4]).toBe('deleted-folder');
	expect(fallback?.[4]).toBeUndefined();
	expect(fallback?.[5]).not.toBe(primary?.[5]);
	expect(readOpening('follow-up-1')?.notice).toContain('Started at the top level instead.');
});

test('resolves_additional_graph_targets_beyond_opening_propositions', async () => {
	vi.mocked(api.getGraph).mockResolvedValueOnce(
		emptyGraph([
			{
				id: 'n_extra',
				name: 'Quotient rule',
				statement: 'd/dx (f/g)',
				aliases: [],
				created_at: '2026-12-24T00:00:00Z',
				provenance: []
			}
		])
	);
	const screen = await render(PracticeSummaryCard, {
		args: {
			summary: 'Check quotient rule.',
			solid: [],
			needsPractice: [{ area: 'Quotient rule', note: 'Sign in numerator.', targets: ['n_extra'] }],
			remedialTeach: []
		},
		toolCallId: 'sum3',
		sessionId: 'prac-3',
		sessionTitle: 'Derivatives',
		folderId: 'f1',
		graphMeta: { propositions: [], syllabusBlock: { folder_id: 'f1', block_id: 'b1' } }
	});
	await screen.getByTestId('practice-again').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalledTimes(1));
	const call = vi.mocked(api.createSession).mock.calls[0]!;
	expect(call[2]).toEqual({
		propositions: [{ id: 'n_extra', name: 'Quotient rule', statement: 'd/dx (f/g)' }],
		syllabus_block: { folder_id: 'f1', block_id: 'b1' }
	});
});
