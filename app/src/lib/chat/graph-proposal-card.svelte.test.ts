import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import GraphProposalCard from './graph-proposal-card.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	applyGraphProposal: vi.fn(),
	dismissGraphProposal: vi.fn()
}));

const result: api.ToolResult = {
	kind: 'tool_result',
	entry_id: 'r',
	tool_name: 'propose_graph_changes',
	tool_call_id: 'p',
	text: 'Shown',
	is_error: false,
	details: {
		summary: 'Review graph changes',
		items: [
			{
				id: 'item-1',
				change: { kind: 'add_idea' },
				dependencies: [],
				preview: {
					title: 'Add idea · Energy',
					before: [],
					after: ['Energy: It is conserved.'],
					warning: null,
					dropped_chains: [],
					match: 'Already in your graph as Energy: adds this wording to it.'
				}
			},
			{
				id: 'item-2',
				change: { kind: 'add_chain' },
				dependencies: ['item-1'],
				preview: {
					title: 'Add chain',
					before: [],
					after: ['Energy → Balance'],
					warning: null,
					dropped_chains: [],
					match: null
				}
			},
			{
				id: 'item-3',
				change: { kind: 'delete_idea' },
				dependencies: [],
				preview: {
					title: 'Delete idea',
					before: ['Old: Obsolete statement.'],
					after: [],
					warning: 'This cannot be undone.',
					dropped_chains: ['Old → Balance'],
					match: null
				}
			}
		]
	}
};

beforeEach(() => vi.clearAllMocks());

test('a_chain_cannot_be_selected_without_its_new_idea_and_only_selected_items_are_sent', async () => {
	vi.mocked(api.applyGraphProposal).mockResolvedValue({
		tool_call_id: 'p',
		items: [
			{ id: 'item-1', status: 'dismissed' },
			{ id: 'item-2', status: 'dismissed' },
			{ id: 'item-3', status: 'applied' }
		]
	});
	const screen = await render(GraphProposalCard, { result, sessionId: 'chat' });
	await expect
		.element(screen.getByText('Already in your graph as Energy: adds this wording to it.'))
		.toBeVisible();
	await screen.getByRole('checkbox', { name: 'Add idea · Energy' }).click();
	await expect.element(screen.getByRole('checkbox', { name: 'Add chain' })).toBeDisabled();
	await expect.element(screen.getByRole('checkbox', { name: 'Add chain' })).not.toBeChecked();
	await screen.getByRole('button', { name: 'Apply', exact: true }).click();
	expect(api.applyGraphProposal).toHaveBeenCalledWith('chat', 'p', ['item-3']);
	await expect
		.element(screen.getByTestId('graph-proposal-card'))
		.toHaveAttribute('data-state', 'decided');
});

test('extraction_refusal_keeps_the_card_open_for_retry_and_dismiss_is_available', async () => {
	vi.mocked(api.applyGraphProposal).mockRejectedValue(
		new api.ApiError(409, undefined, 'Extraction is running')
	);
	vi.mocked(api.dismissGraphProposal).mockResolvedValue({
		tool_call_id: 'p',
		items: [{ id: 'item-1', status: 'dismissed' }]
	});
	const screen = await render(GraphProposalCard, { result, sessionId: 'chat' });
	await screen.getByRole('button', { name: 'Apply', exact: true }).click();
	await expect.element(screen.getByRole('alert')).toHaveTextContent('Extraction is running');
	await expect
		.element(screen.getByTestId('graph-proposal-card'))
		.toHaveAttribute('data-state', 'open');
	await screen.getByRole('button', { name: 'Dismiss', exact: true }).click();
	await expect
		.element(screen.getByTestId('graph-proposal-card'))
		.toHaveAttribute('data-state', 'decided');
});

test('saved_outcomes_show_after_reload_without_action_controls', async () => {
	const screen = await render(GraphProposalCard, {
		result,
		sessionId: 'chat',
		saved: {
			tool_call_id: 'p',
			items: [
				{ id: 'item-1', status: 'stale' },
				{ id: 'item-2', status: 'failed', error: 'Required idea failed' },
				{ id: 'item-3', status: 'dismissed' }
			]
		}
	});
	await expect.element(screen.getByText('Changed since proposed')).toBeVisible();
	await expect.element(screen.getByText('Required idea failed')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Apply' })).not.toBeInTheDocument();
});
