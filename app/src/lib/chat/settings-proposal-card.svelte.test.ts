import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import SettingsProposalCard from './settings-proposal-card.svelte';
import { proposalOutcomes, type Preview } from './settings-proposal.js';

const client = vi.hoisted(() => ({ mode: 'sidecar' }));
vi.mock('#lib/api/connection.js', async (original) => ({
	...(await original<typeof import('#lib/api/connection.js')>()),
	clientMode: () => client.mode
}));
vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	applySettingsProposal: vi.fn(),
	dismissSettingsProposal: vi.fn(),
	announceSavedSettings: vi.fn().mockResolvedValue(undefined)
}));

function item(id: string, change: Record<string, unknown>, preview: Preview) {
	return { id, change, snapshot: {}, preview };
}
const quizzing = item(
	'item-1',
	{ type: 'lesson_setting', setting: 'quizzing', value: 'free' },
	{ kind: 'setting', current: 'choice', proposed: 'free' }
);
const research = item(
	'item-2',
	{ type: 'tool_setting', setting: 'tools.research', value: false },
	{ kind: 'setting', current: true, proposed: false }
);
const model = item(
	'item-3',
	{ type: 'model_slot', slot: 'cheap' },
	{
		kind: 'model_slot',
		current: null,
		proposed: { account_label: 'Claude Code', model_name: 'Haiku', thinking_level: 'low' }
	}
);

function proposal(items: unknown[]): api.ToolResult {
	return {
		kind: 'tool_result',
		entry_id: 'tr_1',
		tool_call_id: 'tc_1',
		tool_name: 'propose_settings_change',
		text: 'Proposal card shown to the learner.',
		is_error: false,
		details: { summary: 'Practise recall without web research.', items }
	};
}

function outcome(items: api.ProposalOutcome['items']): api.ProposalOutcome {
	return { tool_call_id: 'tc_1', items };
}

beforeEach(() => {
	vi.clearAllMocks();
	client.mode = 'sidecar';
});

test('every_change_starts_ticked_and_apply_sends_only_the_ticked_ids', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([
			{ id: 'item-1', status: 'applied' },
			{ id: 'item-2', status: 'dismissed' },
			{ id: 'item-3', status: 'applied' }
		])
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([quizzing, research, model]),
		sessionId: 's_1'
	});
	await expect
		.element(screen.getByTestId('settings-proposal-summary'))
		.toHaveTextContent('Practise recall without web research.');
	const changes = screen.getByTestId('settings-proposal-change');
	await expect
		.element(changes.nth(0))
		.toHaveTextContent('Multiple choice → changes to Free recall');
	await expect.element(changes.nth(1)).toHaveTextContent('On → changes to Off');
	await expect
		.element(changes.nth(2))
		.toHaveTextContent('Not set → changes to Claude Code · Haiku · Low');
	await expect.element(screen.getByRole('checkbox', { name: 'Quizzing' })).toBeChecked();
	await expect.element(screen.getByRole('checkbox', { name: 'Cheap model' })).toBeChecked();

	await screen.getByRole('checkbox', { name: 'Tool · research' }).click();
	await screen.getByRole('button', { name: 'Apply' }).click();
	expect(api.applySettingsProposal).toHaveBeenCalledExactlyOnceWith('s_1', 'tc_1', [
		'item-1',
		'item-3'
	]);

	const outcomes = screen.getByTestId('settings-proposal-outcome');
	await expect.element(outcomes.nth(0)).toMatchTextContent(/Applied/);
	await expect.element(outcomes.nth(1)).toMatchTextContent(/Dismissed/);
	await expect.element(screen.getByRole('button', { name: 'Apply' })).not.toBeInTheDocument();
	await expect.element(screen.getByRole('button', { name: 'Dismiss' })).not.toBeInTheDocument();
	await expect.element(screen.getByRole('checkbox')).not.toBeInTheDocument();
});

test('apply_is_disabled_with_nothing_ticked_and_dismiss_decides_the_whole_card', async () => {
	vi.mocked(api.dismissSettingsProposal).mockResolvedValueOnce(
		outcome([{ id: 'item-1', status: 'dismissed' }])
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([quizzing]),
		sessionId: 's_1'
	});
	await screen.getByRole('checkbox', { name: 'Quizzing' }).click();
	await expect.element(screen.getByRole('button', { name: 'Apply' })).toBeDisabled();
	await screen.getByRole('button', { name: 'Dismiss' }).click();
	expect(api.dismissSettingsProposal).toHaveBeenCalledExactlyOnceWith('s_1', 'tc_1');
	await expect
		.element(screen.getByTestId('settings-proposal-outcome'))
		.toHaveAttribute('data-status', 'dismissed');
});

test('a_pending_apply_disables_the_card', async () => {
	let finish!: (value: api.ProposalOutcome) => void;
	vi.mocked(api.applySettingsProposal).mockReturnValueOnce(
		new Promise((resolve) => (finish = resolve))
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([quizzing]),
		sessionId: 's_1'
	});
	await screen.getByRole('button', { name: 'Apply' }).click();
	await expect.element(screen.getByRole('button', { name: 'Applying…' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Dismiss' })).toBeDisabled();
	await expect.element(screen.getByRole('checkbox', { name: 'Quizzing' })).toBeDisabled();
	finish(outcome([{ id: 'item-1', status: 'applied' }]));
	await expect.element(screen.getByTestId('settings-proposal-outcome')).toBeVisible();
});

test('a_saved_marker_shows_each_items_outcome_without_buttons', async () => {
	const marker: api.Entry = {
		kind: 'marker',
		entry_id: 'settings_outcome_s_1_tc_1',
		marker_type: 'settings-proposal-outcome',
		content: 'outcome',
		display: true,
		details: {
			tool_call_id: 'tc_1',
			items: [
				{ id: 'item-1', status: 'stale', current: 'free' },
				{ id: 'item-2', status: 'failed', error: 'Could not write settings.' },
				{
					id: 'item-3',
					status: 'stale',
					current: { account: 'fake', model: 'other', thinking_level: null }
				}
			]
		}
	};
	const screen = await render(SettingsProposalCard, {
		result: proposal([quizzing, research, model]),
		sessionId: 's_1',
		saved: proposalOutcomes([marker]).get('tc_1')
	});
	const outcomes = screen.getByTestId('settings-proposal-outcome');
	await expect.element(outcomes.nth(0)).toMatchTextContent(/Changed since proposed/);
	await expect.element(outcomes.nth(0)).toMatchTextContent(/Now: Free recall/);
	await expect.element(outcomes.nth(1)).toMatchTextContent(/Failed/);
	await expect.element(outcomes.nth(1)).toMatchTextContent(/Could not write settings\./);
	await expect.element(outcomes.nth(2)).toMatchTextContent(/Now: account fake · other/);
	await expect.element(screen.getByRole('button')).not.toBeInTheDocument();
});

test('an_mcp_command_card_warns_and_shows_the_full_command', async () => {
	const add = item(
		'item-1',
		{ type: 'mcp_add_server' },
		{
			kind: 'mcp_command',
			server_name: 'Notes',
			current: null,
			executable: '/usr/local/bin/notes-mcp',
			args: ['--root', '/home/me/My Notes', ''],
			env_set: { NOTES_MODE: 'read only' },
			env_kept: [],
			env_removed: []
		}
	);
	const edit = item(
		'item-2',
		{ type: 'mcp_edit_server' },
		{
			kind: 'mcp_command',
			server_name: 'Search',
			current: { command: 'search', args: ['--old'], env_names: ['SEARCH_TOKEN', 'DEBUG'] },
			executable: '/usr/bin/search',
			args: [],
			env_set: {},
			env_kept: ['SEARCH_TOKEN'],
			env_removed: ['DEBUG']
		}
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([add, edit]),
		sessionId: 's_1'
	});
	const first = screen.getByTestId('settings-proposal-item').nth(0);
	await expect
		.element(first.getByTestId('settings-proposal-warning'))
		.toHaveTextContent('Applying runs this program on this computer and runs Test connection.');
	await expect
		.element(first.getByTestId('settings-proposal-executable'))
		.toHaveTextContent('/usr/local/bin/notes-mcp');
	const args = first.getByTestId('settings-proposal-arg');
	await expect.element(args.nth(0)).toHaveTextContent('--root');
	await expect.element(args.nth(1)).toHaveTextContent('/home/me/My Notes');
	await expect.element(args.nth(2)).toHaveTextContent('""');
	await expect
		.element(first.getByTestId('settings-proposal-env'))
		.toHaveTextContent('NOTES_MODE=read only');
	const second = screen.getByTestId('settings-proposal-item').nth(1);
	await expect.element(second).toMatchTextContent(/Saved now: search --old/);
	await expect.element(second).toMatchTextContent(/Kept with their saved values SEARCH_TOKEN/);
	await expect.element(second).toMatchTextContent(/Removed DEBUG/);
	await expect.element(second.getByTestId('settings-proposal-warning')).toBeVisible();
});

test('a_prompt_change_shows_a_collapsed_line_diff', async () => {
	const prompt = item(
		'item-1',
		{ type: 'prompt_text', path: 'teacher/00-base.md' },
		{
			kind: 'prompt',
			current_text: 'Ask one question.\nBe brief.',
			proposed_text: 'Ask one question.\nUse an example.',
			current_enabled: false,
			proposed_enabled: true
		}
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([prompt]),
		sessionId: 's_1'
	});
	const diff = screen.getByTestId('settings-proposal-diff');
	await expect.element(diff).not.toBeInTheDocument();
	await screen.getByText('Changes to the text in use (+1 −1 lines)').click();
	await expect.element(diff).toBeVisible();
	await expect.element(diff).toMatchTextContent(/removed: Be brief\./);
	await expect.element(diff).toMatchTextContent(/added: Use an example\./);
});

test('a_tool_selection_shows_the_agent_and_what_changes', async () => {
	const selection = item(
		'item-1',
		{ type: 'mcp_tool_selection' },
		{
			kind: 'mcp_selection',
			server_name: 'Notes',
			agent: 'teacher',
			current: ['echo'],
			proposed: ['shout']
		}
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([selection]),
		sessionId: 's_1'
	});
	await expect.element(screen.getByRole('checkbox', { name: /Notes for teacher/ })).toBeChecked();
	await expect
		.element(screen.getByTestId('settings-proposal-item'))
		.toMatchTextContent(/Added: shout · Removed: echo/);
});

test('a_refused_apply_shows_the_servers_error_and_keeps_the_card_open', async () => {
	vi.mocked(api.applySettingsProposal).mockRejectedValueOnce(
		new api.ApiError(409, undefined, 'This session is busy — try again when it finishes')
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([quizzing]),
		sessionId: 's_1'
	});
	await screen.getByRole('button', { name: 'Apply' }).click();
	await expect
		.element(screen.getByTestId('settings-proposal-error'))
		.toHaveTextContent('This session is busy — try again when it finishes');
	await expect.element(screen.getByRole('button', { name: 'Apply' })).toBeEnabled();
});

const look = { font_family: null, font_size: 13, ligatures: false, colors: null };
const proposedColors = {
	background: '#1a1b26',
	foreground: '#c0caf5',
	cursor: '#c0caf5',
	selection_background: '#33467c',
	palette: Array.from({ length: 16 }, (_, index) => `#${index.toString(16).repeat(6)}`)
};
const terminal = item(
	'item-1',
	{ type: 'terminal_appearance', font_size: 16 },
	{
		kind: 'terminal_appearance',
		current: look,
		proposed: { font_family: 'Fira Code', font_size: 16, colors: proposedColors }
	}
);

test('a_terminal_appearance_item_shows_the_proposed_font_size_and_swatches', async () => {
	const screen = await render(SettingsProposalCard, {
		result: proposal([terminal]),
		sessionId: 's1'
	});
	const change = screen.getByTestId('settings-proposal-terminal');
	await expect.element(change).toBeVisible();
	const text = change.element().textContent?.replace(/\s+/g, ' ');
	expect(text).toContain('Font: System default → changes to Fira Code');
	expect(text).toContain('Size: 13 px → changes to 16 px');
	expect(text).not.toContain('Ligatures');
	await expect.element(change.getByTestId('terminal-swatches')).toBeVisible();
});

test('a_change_to_only_the_selected_text_color_is_shown', async () => {
	const colors = { ...proposedColors, selection_foreground: null };
	const change = item(
		'item-1',
		{ type: 'terminal_appearance' },
		{
			kind: 'terminal_appearance',
			current: { ...look, colors },
			proposed: { colors: { ...colors, selection_foreground: '#fedcba' } }
		}
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([change]),
		sessionId: 's1'
	});
	const text = screen.getByTestId('settings-proposal-terminal').element().textContent;
	expect(text?.replace(/\s+/g, ' ')).toContain(
		'Selected text: keeps its colors → changes to #fedcba'
	);
});

test('applying_a_terminal_appearance_item_tells_open_terminals_the_settings_changed', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([{ id: 'item-1', status: 'applied' }])
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([terminal]),
		sessionId: 's1'
	});
	await screen.getByRole('button', { name: 'Apply' }).click();
	await vi.waitFor(() => expect(api.announceSavedSettings).toHaveBeenCalledTimes(1));
});

test('a_stale_terminal_appearance_item_lists_what_the_terminal_has_now', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([{ id: 'item-1', status: 'stale', current: { font_size: 20 } }])
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([terminal]),
		sessionId: 's1'
	});
	await screen.getByRole('button', { name: 'Apply' }).click();
	await expect.element(screen.getByText('Size now: 20 px')).toBeVisible();
	expect(api.announceSavedSettings).not.toHaveBeenCalled();
});

test('a_terminal_proposal_cannot_be_decided_on_a_client_without_terminals', async () => {
	client.mode = 'remote';
	const screen = await render(SettingsProposalCard, {
		result: proposal([quizzing, { ...terminal, id: 'item-9' }]),
		sessionId: 's1'
	});
	await expect.element(screen.getByTestId('settings-proposal-laptop-note')).toBeVisible();
	await expect.element(screen.getByRole('button', { name: 'Apply' })).toBeDisabled();
	await expect.element(screen.getByRole('button', { name: 'Dismiss' })).toBeDisabled();
	await expect.element(screen.getByRole('checkbox').first()).toBeDisabled();
});

const mathSymbol = item(
	'item-1',
	{ type: 'math_symbol_set', name: 'entails', latex: '\\models', aliases: ['semantic entailment'] },
	{
		kind: 'math_symbol',
		current: null,
		proposed: { name: 'entails', latex: '\\models', aliases: ['semantic entailment'] }
	}
);

test('a_math_symbol_item_renders_katex_and_announces_saved_settings_on_apply', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([{ id: 'item-1', status: 'applied' }])
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([mathSymbol]),
		sessionId: 's1'
	});
	const change = screen.getByTestId('settings-proposal-math-symbol');
	await expect.element(change).toBeVisible();
	const text = change.element().textContent ?? '';
	expect(text).toContain('entails');
	expect(text).toContain('\\models');
	expect(text).toContain('semantic entailment');
	expect(change.element().querySelector('.katex')).toBeTruthy();

	await screen.getByRole('button', { name: 'Apply' }).click();
	await vi.waitFor(() => expect(api.announceSavedSettings).toHaveBeenCalledTimes(1));
});

test('a_stale_math_symbol_item_reports_its_current_value', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([
			{
				id: 'item-1',
				status: 'stale',
				current: { name: 'models', latex: '\\models', aliases: ['satisfies'] }
			}
		])
	);
	const screen = await render(SettingsProposalCard, {
		result: proposal([mathSymbol]),
		sessionId: 's1'
	});
	await screen.getByRole('button', { name: 'Apply' }).click();
	await expect.element(screen.getByText('Now: models (\\models) (satisfies)')).toBeVisible();
	expect(api.announceSavedSettings).not.toHaveBeenCalled();
});

const folderInstructions = item(
	'item-1',
	{ type: 'folder_instructions', folder_id: 'f_phys', instructions: 'Use SI units.\nBe concise.' },
	{
		kind: 'folder_instructions',
		folder_path: 'Physics',
		current: null,
		proposed: 'Use SI units.\nBe concise.'
	}
);

test('a_folder_instructions_item_shows_diff_and_announces_graph_changed_on_apply', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([{ id: 'item-1', status: 'applied' }])
	);
	const onGraphChanged = vi.fn();
	window.addEventListener('verstehen:graph-changed', onGraphChanged);
	try {
		const screen = await render(SettingsProposalCard, {
			result: proposal([folderInstructions]),
			sessionId: 's1'
		});
		await expect.element(screen.getByText('Set folder instructions: Physics')).toBeVisible();
		await screen.getByText('Changes to folder instructions (+2 −0 lines)').click();
		const diff = screen.getByTestId('settings-proposal-diff');
		await expect.element(diff).toBeVisible();
		expect(diff.element().querySelectorAll('[data-diff="added"]').length).toBe(2);
		expect(diff.element().querySelectorAll('[data-diff="removed"]').length).toBe(0);

		await screen.getByRole('button', { name: 'Apply' }).click();
		await vi.waitFor(() => expect(onGraphChanged).toHaveBeenCalledTimes(1));
	} finally {
		window.removeEventListener('verstehen:graph-changed', onGraphChanged);
	}
});

test('a_stale_folder_instructions_item_reports_edited_or_deleted_folder', async () => {
	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([
			{
				id: 'item-1',
				status: 'stale',
				current: { deleted: false, instructions: 'Edited manually.' }
			}
		])
	);
	const edited = await render(SettingsProposalCard, {
		result: proposal([folderInstructions]),
		sessionId: 's1'
	});
	await edited.getByRole('button', { name: 'Apply' }).click();
	await expect.element(edited.getByText('Now: custom instructions')).toBeVisible();
	await edited.getByText('Text now in use').click();
	await expect.element(edited.getByText('Edited manually.')).toBeVisible();

	vi.mocked(api.applySettingsProposal).mockResolvedValueOnce(
		outcome([{ id: 'item-1', status: 'stale', current: { deleted: true } }])
	);
	const deleted = await render(SettingsProposalCard, {
		result: proposal([folderInstructions]),
		sessionId: 's1'
	});
	await deleted.getByRole('button', { name: 'Apply' }).click();
	await expect.element(deleted.getByText('Now: the folder no longer exists')).toBeVisible();
});
