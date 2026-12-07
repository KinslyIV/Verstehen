import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import * as api from '#lib/api/client.js';
import CoverageMenuBlock from './coverage-menu-block.svelte';

vi.mock('#lib/api/client.js', async (original) => ({
	...(await original<typeof api>()),
	getSessionCoverage: vi.fn(),
	extractCoverage: vi.fn()
}));

const coverage = (overrides: Partial<api.SessionCoverage> = {}): api.SessionCoverage => ({
	total_messages: 4,
	covered_count: 1,
	uncovered_count: 3,
	covered_tokens: 500,
	uncovered_tokens: 2048,
	running: false,
	last_folded_at: null,
	failure_reason: null,
	unreadable_reason: null,
	...overrides
});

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
	vi.mocked(api.getSessionCoverage).mockReset();
	vi.mocked(api.extractCoverage).mockReset();
});

test('failed_coverage_refresh_keeps_block_visible_and_shows_refresh_error', async () => {
	vi.mocked(api.getSessionCoverage)
		.mockResolvedValueOnce(coverage())
		.mockRejectedValueOnce(new Error('503 unavailable'));
	const screen = await render(CoverageMenuBlock, { sessionId: 's1' });
	await expect.element(screen.getByTestId('ctx-coverage')).toBeVisible();
	await expect.element(screen.getByText('2.0k tok uncovered')).toBeVisible();

	window.dispatchEvent(new CustomEvent('verstehen:extractions-changed'));
	await expect
		.element(screen.getByTestId('ctx-extract-error'))
		.toHaveTextContent('Could not refresh extraction status.');
	await expect.element(screen.getByTestId('ctx-coverage')).toBeVisible();
	await expect.element(screen.getByText('2.0k tok uncovered')).toBeVisible();
});

test('overlapping_coverage_reads_serialize_and_coalesce_around_manual_extract', async () => {
	const prePostRead = deferred<api.SessionCoverage | null>();
	const postPostRead = deferred<api.SessionCoverage | null>();
	vi.mocked(api.getSessionCoverage)
		.mockResolvedValueOnce(coverage())
		.mockReturnValueOnce(prePostRead.promise)
		.mockReturnValueOnce(postPostRead.promise);
	vi.mocked(api.extractCoverage).mockResolvedValue({ started: true, running: true });

	const screen = await render(CoverageMenuBlock, { sessionId: 's1' });
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Extract now');

	window.dispatchEvent(new CustomEvent('verstehen:extractions-changed'));
	await vi.waitFor(() => expect(api.getSessionCoverage).toHaveBeenCalledTimes(2));

	await screen.getByTestId('ctx-extract').click();
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Running');
	expect(api.getSessionCoverage).toHaveBeenCalledTimes(2);

	prePostRead.resolve(coverage({ running: false }));
	await vi.waitFor(() => expect(api.getSessionCoverage).toHaveBeenCalledTimes(3));
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Running');

	postPostRead.resolve(
		coverage({ running: false, failure_reason: 'Extraction failed. Try again.' })
	);
	await expect.element(screen.getByTestId('ctx-extract')).toHaveTextContent('Try again');
	await expect
		.element(screen.getByTestId('ctx-extract-error'))
		.toHaveTextContent('Extraction failed. Try again.');
});

test('a_failed_completion_read_retries_while_the_last_known_state_is_running', async () => {
	vi.mocked(api.getSessionCoverage)
		.mockResolvedValueOnce(coverage({ running: true }))
		.mockRejectedValueOnce(new Error('503 unavailable'))
		.mockResolvedValue(coverage({ running: false }));
	const screen = await render(CoverageMenuBlock, { sessionId: 's1' });
	await expect.element(screen.getByTestId('ctx-coverage-running')).toBeVisible();

	window.dispatchEvent(new CustomEvent('verstehen:extractions-changed'));
	await expect.element(screen.getByTestId('ctx-extract')).toBeEnabled();
	await expect.element(screen.getByTestId('ctx-coverage-running')).not.toBeInTheDocument();
	expect(api.getSessionCoverage).toHaveBeenCalledTimes(3);
});
