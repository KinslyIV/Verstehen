import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import ExtractNowButton from './extract-now-button.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	extractCoverage: vi.fn()
}));

const deferred = <T>() => {
	let resolve!: (value: T) => void;
	let reject!: (reason: unknown) => void;
	const promise = new Promise<T>((done, fail) => {
		resolve = done;
		reject = fail;
	});
	return { promise, resolve, reject };
};

beforeEach(() => {
	vi.mocked(api.extractCoverage).mockReset();
});

test('fresh_post_refusal_is_preserved_even_when_an_older_failure_reason_is_present', async () => {
	const older = 'Extraction failed. Try again.';
	const refusal = 'No model configured — set up your models first';
	vi.mocked(api.extractCoverage).mockRejectedValue(
		new api.ApiError(503, 'models_not_configured', refusal)
	);
	const refresh = vi.fn(async () => {
		await screen.rerender({
			sessionId: 's1',
			busy: false,
			complete: false,
			testid: 'ctx-extract',
			failure: older,
			onstarted: refresh
		});
	});
	const screen = await render(ExtractNowButton, {
		sessionId: 's1',
		busy: false,
		complete: false,
		testid: 'ctx-extract',
		failure: older,
		onstarted: () => refresh()
	});
	await expect.element(screen.getByTestId('ctx-extract-error')).toHaveTextContent(older);
	await screen.getByTestId('ctx-extract').click();
	await expect.element(screen.getByTestId('ctx-extract-error')).toHaveTextContent(refusal);
	expect(refresh).toHaveBeenCalledOnce();
});

test('200_nothing_uncovered_and_409_await_onstarted_and_settle_cleanly', async () => {
	const first = deferred<{ started: boolean; running: boolean }>();
	vi.mocked(api.extractCoverage).mockReturnValueOnce(first.promise);
	const refreshDone = deferred<void>();
	const screen = await render(ExtractNowButton, {
		sessionId: 's1',
		busy: false,
		complete: false,
		testid: 'ctx-extract',
		onstarted: () => refreshDone.promise
	});

	await screen.getByTestId('ctx-extract').click();
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Running');
	first.resolve({ started: false, running: false });
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Running');
	refreshDone.resolve();
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Extract now');
	await expect.element(screen.getByTestId('ctx-extract-error')).not.toBeInTheDocument();

	vi.mocked(api.extractCoverage).mockResolvedValueOnce({ started: false, running: true });
	await screen.rerender({
		sessionId: 's1',
		busy: false,
		complete: false,
		testid: 'ctx-extract',
		onstarted: async () => {}
	});
	await screen.getByTestId('ctx-extract').click();
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Extract now');
	await expect.element(screen.getByTestId('ctx-extract-error')).not.toBeInTheDocument();
});

test('post_refusal_survives_a_busy_update_published_while_the_post_is_pending', async () => {
	const refusal = 'Sign in to your provider first';
	vi.mocked(api.extractCoverage).mockRejectedValue(new api.ApiError(503, 'unavailable', refusal));
	const props = { sessionId: 's1', complete: false, testid: 'ctx-extract' };
	const refreshDone = deferred<void>();
	const screen = await render(ExtractNowButton, {
		...props,
		busy: false,
		onstarted: () => refreshDone.promise
	});
	await screen.getByTestId('ctx-extract').click();
	await screen.rerender({ ...props, busy: true, onstarted: () => refreshDone.promise });
	await screen.rerender({ ...props, busy: false, onstarted: () => refreshDone.promise });
	refreshDone.resolve();
	await expect.element(screen.getByTestId('ctx-extract-error')).toHaveTextContent(refusal);
});
