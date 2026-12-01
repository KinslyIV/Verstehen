import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import {
	closePaneTerminal,
	closeTerminal,
	getCodeSession,
	listSessionTerminals,
	listTerminalAgents,
	openTerminal,
	saveCodeLayout
} from '#lib/api/client.js';
import CodePageHost from './fixtures/code-page-host.svelte';
import { forgetCodeSession } from './live-terminals.svelte.js';

vi.mock('#lib/api/client.js', () => ({
	closePaneTerminal: vi.fn(),
	closeTerminal: vi.fn(),
	getCodeSession: vi.fn(),
	listSessionTerminals: vi.fn(),
	listTerminalAgents: vi.fn(),
	openTerminal: vi.fn(),
	saveCodeLayout: vi.fn()
}));
vi.mock('./terminal-pane.svelte', () => import('./fixtures/terminal-pane-stub.svelte'));

const savedLayout = {
	tabs: [{ id: 'tab-1', direction: null, ratio: 0.5, panes: [{ id: 'pane-1', kind: 'shell' }] }],
	activeTabId: 'tab-1'
};
const events: string[] = [];

beforeEach(() => {
	events.length = 0;
	vi.mocked(getCodeSession)
		.mockReset()
		.mockResolvedValue({ id: 's1', folder: '/p', layout: savedLayout } as never);
	vi.mocked(listTerminalAgents)
		.mockReset()
		.mockResolvedValue([{ kind: 'shell', label: 'Shell' }]);
	vi.mocked(listSessionTerminals).mockReset().mockResolvedValue([]);
	vi.mocked(openTerminal)
		.mockReset()
		.mockImplementation(async (sessionId, paneId, kind = 'shell') => {
			events.push(`open ${paneId}`);
			return { id: `t-${paneId}`, session_id: sessionId, kind };
		});
	vi.mocked(closeTerminal)
		.mockReset()
		.mockImplementation(async (terminalId) => void events.push(`close ${terminalId}`));
	vi.mocked(closePaneTerminal)
		.mockReset()
		.mockImplementation(async (_sessionId, paneId) => void events.push(`close ${paneId}`));
	vi.mocked(saveCodeLayout)
		.mockReset()
		.mockImplementation(async (_id, layout) => {
			const panes = (layout as typeof savedLayout).tabs.reduce(
				(sum, tab) => sum + tab.panes.length,
				0
			);
			events.push(`save ${panes}`);
		});
});

afterEach(() => forgetCodeSession('s1'));

test('a_new_tab_is_saved_in_the_layout_before_its_terminal_opens', async () => {
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	events.length = 0;
	vi.mocked(saveCodeLayout).mockClear();
	vi.mocked(openTerminal).mockClear();
	let release: () => void = () => undefined;
	vi.mocked(saveCodeLayout).mockImplementationOnce(async () => {
		await new Promise<void>((resolve) => (release = resolve));
		events.push('save done');
	});
	await screen.getByTestId('code-add-tab').click();
	await screen.getByTestId('code-add-agent-shell').click();
	await vi.waitFor(() => expect(saveCodeLayout).toHaveBeenCalledTimes(1));
	expect(openTerminal).not.toHaveBeenCalled();
	release();
	await vi.waitFor(() => expect(openTerminal).toHaveBeenCalledTimes(1));
	expect(events).toEqual(['save done', expect.stringMatching(/^open /)]);
});

test('a_closed_tab_deletes_its_terminal_before_the_reduced_layout_is_saved', async () => {
	vi.mocked(listSessionTerminals).mockResolvedValue([
		{ terminal_id: 't-live', pane_id: 'pane-1', kind: 'shell', exited: false }
	]);
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-live');
	events.length = 0;
	let release: () => void = () => undefined;
	vi.mocked(closePaneTerminal).mockImplementationOnce(async () => {
		await new Promise<void>((resolve) => (release = resolve));
		events.push('close pane-1');
	});
	await screen.getByTestId('code-tab-close').click();
	await vi.waitFor(() => expect(closePaneTerminal).toHaveBeenCalledWith('s1', 'pane-1'));
	expect(saveCodeLayout).not.toHaveBeenCalled();
	await expect.element(screen.getByTestId('stub-pane')).toBeVisible();
	release();
	await vi.waitFor(() => expect(saveCodeLayout).toHaveBeenCalledTimes(1));
	expect(events).toEqual(['close pane-1', 'save 0']);
	await expect.element(screen.getByTestId('code-empty')).toBeVisible();
});

test('a_failed_close_keeps_the_pane_with_a_retry_and_a_pane_without_a_terminal_id_is_closed_by_pane_id', async () => {
	vi.mocked(openTerminal).mockRejectedValue(new Error('response lost'));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByText('response lost')).toBeVisible();
	vi.mocked(closePaneTerminal).mockRejectedValueOnce(new Error('close offline'));
	await screen.getByTestId('code-tab-close').click();
	await expect.element(screen.getByText('close offline')).toBeVisible();
	await expect.element(screen.getByTestId('stub-pane')).toBeVisible();
	expect(saveCodeLayout).not.toHaveBeenCalledWith('s1', expect.objectContaining({ tabs: [] }));
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect.element(screen.getByTestId('code-empty')).toBeVisible();
	expect(closePaneTerminal).toHaveBeenCalledTimes(2);
	expect(closePaneTerminal).toHaveBeenLastCalledWith('s1', 'pane-1');
	expect(saveCodeLayout).toHaveBeenLastCalledWith('s1', expect.objectContaining({ tabs: [] }));
});

test('a_failed_restore_keeps_the_controls_disabled_and_retry_runs_it_again', async () => {
	vi.mocked(getCodeSession).mockRejectedValueOnce(new Error('offline'));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByText('offline')).toBeVisible();
	await expect.element(screen.getByTestId('code-add-tab')).toBeDisabled();
	await expect.element(screen.getByTestId('code-split-right')).toBeDisabled();
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	await expect.element(screen.getByTestId('code-add-tab')).toBeEnabled();
});

test('an_exited_terminal_is_discarded_on_reload_and_the_pane_gets_a_fresh_one', async () => {
	vi.mocked(listSessionTerminals).mockResolvedValue([
		{ terminal_id: 't-dead', pane_id: 'pane-1', kind: 'shell', exited: true }
	]);
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	expect(closeTerminal).toHaveBeenCalledWith('t-dead');
	expect(openTerminal).toHaveBeenCalledTimes(1);
});

test('a_failed_new_tab_save_opens_no_terminal_and_retry_saves_again_then_opens', async () => {
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	vi.mocked(saveCodeLayout).mockRejectedValueOnce(new Error('save offline'));
	await screen.getByTestId('code-add-tab').click();
	await screen.getByTestId('code-add-agent-shell').click();
	await expect.element(screen.getByText('save offline')).toBeVisible();
	expect(openTerminal).toHaveBeenCalledTimes(1);
	await screen.getByRole('button', { name: 'Retry' }).click();
	await vi.waitFor(() => expect(openTerminal).toHaveBeenCalledTimes(2));
	await expect.element(screen.getByText('save offline')).not.toBeInTheDocument();
});

test('a_failed_split_save_opens_no_terminal_and_retry_opens_it', async () => {
	const screen = await render(CodePageHost);
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	vi.mocked(saveCodeLayout).mockRejectedValueOnce(new Error('split offline'));
	await screen.getByTestId('code-split-right').click();
	await expect.element(screen.getByText('split offline')).toBeVisible();
	expect(openTerminal).toHaveBeenCalledTimes(1);
	await screen.getByRole('button', { name: 'Retry' }).click();
	await vi.waitFor(() => expect(openTerminal).toHaveBeenCalledTimes(2));
	await expect
		.element(screen.getByTestId('stub-pane').nth(1))
		.toHaveAttribute('data-terminal-id', expect.stringMatching(/^t-/));
});

test('a_cached_restore_saves_the_layout_before_it_opens_a_pane_whose_earlier_open_failed', async () => {
	vi.mocked(saveCodeLayout).mockRejectedValueOnce(new Error('first save offline'));
	const first = await render(CodePageHost);
	await expect.element(first.getByText('first save offline')).toBeVisible();
	expect(openTerminal).not.toHaveBeenCalled();
	await first.unmount();
	events.length = 0;
	const second = await render(CodePageHost);
	await expect
		.element(second.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
	expect(events).toEqual(['save 1', 'open pane-1']);
});

test('a_tab_switch_waits_for_a_pending_close_and_its_reduced_layout_save', async () => {
	const tab = (n: number) => ({
		id: `tab-${n}`,
		direction: null,
		ratio: 0.5,
		panes: [{ id: `pane-${n}`, kind: 'shell' }]
	});
	vi.mocked(getCodeSession).mockResolvedValue({
		id: 's1',
		folder: '/p',
		layout: { tabs: [tab(1), tab(2), tab(3)], activeTabId: 'tab-1' }
	} as never);
	vi.mocked(listSessionTerminals).mockResolvedValue(
		[1, 2, 3].map((n) => ({
			terminal_id: `t-${n}`,
			pane_id: `pane-${n}`,
			kind: 'shell' as const,
			exited: false
		}))
	);
	const screen = await render(CodePageHost);
	await expect.element(screen.getByTestId('stub-pane')).toHaveAttribute('data-terminal-id', 't-1');
	events.length = 0;
	let release: () => void = () => undefined;
	vi.mocked(closePaneTerminal).mockImplementationOnce(async (_sessionId, paneId) => {
		await new Promise<void>((resolve) => (release = resolve));
		events.push(`close ${paneId}`);
	});
	await screen.getByTestId('code-tab-close').first().click();
	await vi.waitFor(() => expect(closePaneTerminal).toHaveBeenCalledTimes(1));
	await screen.getByTestId('code-tab').nth(1).getByRole('button').first().click();
	expect(saveCodeLayout).not.toHaveBeenCalled();
	release();
	await vi.waitFor(() => expect(saveCodeLayout).toHaveBeenCalledTimes(2));
	expect(events).toEqual(['close pane-1', 'save 2', 'save 2']);
});

test('a_failed_terminal_list_shows_the_restore_error_and_retry_restores_the_layout', async () => {
	vi.mocked(listSessionTerminals).mockRejectedValueOnce(new Error('list offline'));
	const screen = await render(CodePageHost);
	await expect.element(screen.getByText('list offline')).toBeVisible();
	await expect.element(screen.getByTestId('code-add-tab')).toBeDisabled();
	expect(openTerminal).not.toHaveBeenCalled();
	expect(closeTerminal).not.toHaveBeenCalled();
	await screen.getByRole('button', { name: 'Retry' }).click();
	await expect
		.element(screen.getByTestId('stub-pane'))
		.toHaveAttribute('data-terminal-id', 't-pane-1');
});
