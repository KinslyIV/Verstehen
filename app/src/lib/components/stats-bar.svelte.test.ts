import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import StatsBar from './stats-bar.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionStats: vi.fn()
}));

const baseStats = (patch: Partial<api.SessionStats> = {}): api.SessionStats => ({
	context_tokens: 2900,
	cache_hit_rate: 0.511,
	claude_code_limits: {},
	totals: {
		dollars: 0,
		runs: 2,
		subscription_runs: 2,
		unpriced_runs: 0,
		subscription_providers: ['ChatGPT'],
		plan_cost_label: 'ChatGPT',
		tokens: {
			input_tokens: 4500,
			output_tokens: 700,
			cache_read_tokens: 2300,
			cache_write_tokens: 0,
			reasoning_tokens: 0
		}
	},
	turns: [
		{
			id: 't1',
			at: '2026-01-01T00:00:00Z',
			role: 'prober',
			account: 'chatgpt:me',
			model: 'gpt-5',
			steps: 1,
			cost_label: 'ChatGPT',
			cache_hit_rate: 0
		},
		{
			id: 't2',
			at: '2026-01-01T00:01:00Z',
			role: 'prober',
			account: 'chatgpt:me',
			model: 'gpt-5',
			steps: 2,
			cost_label: 'ChatGPT',
			cache_hit_rate: 0.92
		}
	],
	...patch
});

beforeEach(() => {
	vi.mocked(api.getSessionStats).mockReset();
});

test('the_summary_has_a_name_even_before_the_first_reply', async () => {
	const stats = baseStats({ context_tokens: null });
	vi.mocked(api.getSessionStats).mockResolvedValue({
		...stats,
		totals: { ...stats.totals, plan_cost_label: null }
	});
	const screen = await render(StatsBar, { sessionId: 's1', busy: false, pick: null });
	await expect.element(screen.getByTestId('stats-summary')).toHaveTextContent('Session stats');
});

test('popover_shows_session_and_per_turn_cache_hit_rates', async () => {
	vi.mocked(api.getSessionStats).mockResolvedValue(baseStats());
	const screen = await render(StatsBar, { sessionId: 's1', busy: false, pick: null });
	const summary = screen.getByTestId('stats-summary');
	await expect.element(summary).toHaveTextContent('Context 2.9k · ChatGPT');
	await summary.click();
	const detail = screen.getByTestId('stats-detail');
	await expect
		.element(detail.getByTestId('stats-cache-hit-rate'))
		.toHaveTextContent('Cache hit rate 51.1%');
	const rates = detail.getByTestId('stats-turn-cache-hit').all();
	expect(rates).toHaveLength(2);
	await expect.element(rates[0]).toHaveTextContent('0.0%');
	await expect.element(rates[1]).toHaveTextContent('92.0%');
});

test('popover_hides_cache_hit_rate_when_provider_reports_none', async () => {
	vi.mocked(api.getSessionStats).mockResolvedValue(
		baseStats({
			cache_hit_rate: null,
			turns: [
				{
					id: 't1',
					at: '2026-01-01T00:00:00Z',
					role: 'teacher',
					account: 'fake',
					model: 'fake',
					steps: 1,
					cost_label: null,
					cache_hit_rate: null
				}
			]
		})
	);
	const screen = await render(StatsBar, { sessionId: 's1', busy: false, pick: null });
	await screen.getByTestId('stats-summary').click();
	const detail = screen.getByTestId('stats-detail');
	await expect.element(detail).toBeVisible();
	expect(detail.getByTestId('stats-cache-hit-rate').all()).toHaveLength(0);
	expect(detail.getByTestId('stats-turn-cache-hit').all()).toHaveLength(0);
});

test('codex_turns_show_their_plan_and_link_to_the_chatgpt_usage_page', async () => {
	const stats = baseStats();
	vi.mocked(api.getSessionStats).mockResolvedValue({
		...stats,
		totals: { ...stats.totals, subscription_providers: ['Codex'], plan_cost_label: 'Codex' }
	});
	const screen = await render(StatsBar, { sessionId: 's1', busy: false, pick: null });
	const summary = screen.getByTestId('stats-summary');
	await expect.element(summary).toHaveTextContent('Context 2.9k · Codex');
	await summary.click();
	await expect.element(screen.getByRole('link', { name: 'Manage ChatGPT usage' })).toBeVisible();
});

test('a_finished_note_edit_refreshes_its_own_session', async () => {
	vi.mocked(api.getSessionStats).mockResolvedValue(baseStats());
	const screen = await render(StatsBar, { sessionId: 's1', busy: false, pick: null });
	const summary = screen.getByTestId('stats-summary');
	await expect.element(summary).toHaveTextContent('Context 2.9k · ChatGPT');
	const finished = (detail: string) =>
		window.dispatchEvent(new CustomEvent('verstehen:note-edit-finished', { detail }));
	finished('other');
	expect(api.getSessionStats).toHaveBeenCalledTimes(1);
	vi.mocked(api.getSessionStats).mockResolvedValue(baseStats({ context_tokens: 3100 }));
	finished('s1');
	await expect.element(summary).toHaveTextContent('Context 3.1k · ChatGPT');
});
