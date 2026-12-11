import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import DeleteSessionDialog from './delete-session-dialog.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getGraph: vi.fn(),
	deleteSession: vi.fn()
}));
const session: api.SessionItem = {
	id: 'chat',
	title: 'Graph chat',
	kind: 'chat',
	updated_at: '2026-12-11T00:00:00Z',
	busy: false
};

beforeEach(() => vi.clearAllMocks());

test('chat_with_graph_provenance_offers_trace_deletion_and_sends_the_selected_mode', async () => {
	vi.mocked(api.getGraph).mockResolvedValue({
		nodes: [{ id: 'n1', provenance: [{ session_id: 'chat' }] }],
		chains: []
	} as unknown as api.GraphSnapshot);
	vi.mocked(api.deleteSession).mockResolvedValue();
	const screen = await render(DeleteSessionDialog, {
		session,
		onclose: vi.fn(),
		ondeleted: vi.fn()
	});
	await expect.element(screen.getByTestId('delete-traces-checkbox')).toBeVisible();
	await screen.getByTestId('delete-traces-checkbox').click();
	await screen.getByRole('button', { name: 'Delete', exact: true }).click();
	expect(api.deleteSession).toHaveBeenCalledWith('chat', 'delete-nodes');
});

test('chat_without_graph_provenance_keeps_the_simple_delete_dialog', async () => {
	vi.mocked(api.getGraph).mockResolvedValue({
		nodes: [],
		chains: []
	} as unknown as api.GraphSnapshot);
	const screen = await render(DeleteSessionDialog, {
		session,
		onclose: vi.fn(),
		ondeleted: vi.fn()
	});
	await expect.element(screen.getByTestId('delete-traces-checkbox')).not.toBeInTheDocument();
});

test('chat_delete_waits_for_the_graph_lookup_and_offers_traces_when_it_fails', async () => {
	let fail = () => {};
	vi.mocked(api.getGraph).mockReturnValue(
		new Promise((_, reject) => {
			fail = () => reject(new Error('offline'));
		})
	);
	const screen = await render(DeleteSessionDialog, {
		session,
		onclose: vi.fn(),
		ondeleted: vi.fn()
	});
	await expect.element(screen.getByTestId('delete-confirm')).toBeDisabled();
	fail();
	await expect.element(screen.getByTestId('delete-traces-checkbox')).toBeVisible();
	await expect.element(screen.getByTestId('delete-confirm')).toBeEnabled();
});
