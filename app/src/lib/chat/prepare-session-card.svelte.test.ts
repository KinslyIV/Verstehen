import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import { models } from '#lib/models/catalog.svelte.js';
import { testCatalog } from '#lib/models/test-fixtures.js';
import { readOpening } from '#lib/session/opening.js';
import PrepareSessionCard from './prepare-session-card.svelte';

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
	createSession: vi.fn()
}));

const result: api.ToolResult = {
	kind: 'tool_result',
	entry_id: 'r',
	tool_name: 'prepare_session',
	tool_call_id: 'call-1',
	text: 'Prepared',
	is_error: false,
	details: { kind: 'teach', title: 'Limits', opening_prompt: 'Teach me limits', folder_id: 'f1' }
};

beforeEach(() => {
	vi.clearAllMocks();
	sessionStorage.clear();
	models.reset();
	vi.mocked(api.refreshModels).mockResolvedValue(undefined);
	vi.mocked(api.getModels).mockResolvedValue(structuredClone(testCatalog));
	vi.mocked(api.createSession).mockResolvedValue({ id: 'new-session' });
});

test('a_retry_after_a_lost_reply_reuses_the_request_id_even_after_a_remount', async () => {
	vi.mocked(api.createSession).mockRejectedValueOnce(new Error('lost reply'));
	const first = await render(PrepareSessionCard, { result, sessionId: 's' });
	await first.getByTestId('prepare-session-start').click();
	await expect.element(first.getByTestId('prepare-session-error')).toBeVisible();
	await first.unmount();
	const second = await render(PrepareSessionCard, { result, sessionId: 's' });
	await second.getByTestId('prepare-session-start').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalled());
	const [lost, retry] = vi.mocked(api.createSession).mock.calls;
	expect(lost[5]).toMatch(/\S/);
	expect(retry[5]).toBe(lost[5]);
	expect(sessionStorage.getItem('verstehen.prepare-launch.s.call-1')).toBeNull();
});

test('a_missing_folder_starts_at_the_top_level_with_its_own_request_id_and_a_note', async () => {
	vi.mocked(api.createSession).mockRejectedValueOnce(
		new api.ApiError(400, 'folder_not_found', 'That folder no longer exists.')
	);
	const card = await render(PrepareSessionCard, { result, sessionId: 's' });
	await card.getByTestId('prepare-session-start').click();
	await vi.waitFor(() => expect(gotoCalls).toHaveBeenCalled());
	const [primary, fallback] = vi.mocked(api.createSession).mock.calls;
	expect(primary[4]).toBe('f1');
	expect(fallback[4]).toBeUndefined();
	expect(fallback[5]).not.toBe(primary[5]);
	await expect.element(card.getByTestId('prepare-session-folder-note')).toBeVisible();
	expect(readOpening('new-session')).toEqual({
		text: 'Teach me limits',
		attempted: false,
		notice: 'That folder no longer exists. Started at the top level instead.'
	});
});
