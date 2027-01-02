import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json', expectedStatuses: [404] });

test('lesson navigation keeps the current panes until the latest lesson is ready', async ({
	page,
	request,
	appendEntries
}) => {
	async function seed(title: string, prose: string, plan: string) {
		const created = await request.post('/api/sessions', { data: { title } });
		expect(created.ok()).toBe(true);
		const { id }: { id: string } = await created.json();
		await appendEntries(id, [
			{ kind: 'user', entry_id: `${id}-u`, text: prose },
			{
				kind: 'assistant',
				entry_id: `${id}-a`,
				stop_reason: 'stop',
				parts: [{ type: 'tool_call', tool_call_id: 'plan', tool_name: 'plan_init', arguments: {} }]
			},
			{
				kind: 'tool_result',
				entry_id: `${id}-p`,
				tool_call_id: 'plan',
				tool_name: 'plan_init',
				is_error: false,
				text: 'Plan',
				details: { ok: true, tree: { nodes: [{ id: 'step', title: plan }], edges: [] } }
			},
			{
				kind: 'assistant',
				entry_id: `${id}-reply`,
				stop_reason: 'stop',
				parts: [{ type: 'text', text: 'Ready to begin.' }]
			}
		]);
		return id;
	}

	const first = await seed('First lesson', 'First conversation', 'First plan step');
	const slow = await seed('Slow lesson', 'Slow conversation', 'Slow plan step');
	const latest = await seed('Latest lesson', 'Latest conversation', 'Latest plan step');
	await page.addInitScript(() => localStorage.setItem('verstehen-right-panel-open', 'true'));
	await page.goto(`/session/${first}`);

	const header = page.getByTestId('session-header');
	const link = (id: string) => page.locator(`a[href="/session/${id}"]`);
	const slowRequested = Promise.withResolvers<void>();
	const releaseSlow = Promise.withResolvers<void>();
	const slowResponse = page.waitForResponse(
		(response) => new URL(response.url()).pathname === `/api/sessions/${slow}`
	);
	let latestReads = 0;
	page.on('request', (request) => {
		if (new URL(request.url()).pathname === `/api/sessions/${latest}`) latestReads++;
	});
	await page.route(`**/api/sessions/${slow}`, async (route) => {
		slowRequested.resolve();
		await releaseSlow.promise;
		await route.continue();
	});

	try {
		await link(slow).click();
		await slowRequested.promise;
		await expect(link(first)).toHaveAttribute('aria-current', 'page');
		await expect(header).toContainText('First lesson');
		await expect(page.getByText('First conversation', { exact: true })).toBeVisible();
		await expect(page.getByText('First plan step', { exact: true })).toBeVisible();
		await expect(page.locator('[data-sidebar-row-key]').filter({ has: link(slow) })).toHaveClass(
			/bg-sidebar-accent\/70/
		);
		await page.screenshot({
			path: test.info().outputPath('pending-lesson.png'),
			animations: 'disabled'
		});

		await link(latest).click();
		await expect(header).toContainText('Latest lesson');
		await expect(page.getByText('Latest conversation', { exact: true })).toBeVisible();
		await expect(page.getByText('Latest plan step', { exact: true })).toBeVisible();
		await page.screenshot({
			path: test.info().outputPath('latest-lesson.png'),
			animations: 'disabled'
		});
	} finally {
		releaseSlow.resolve();
	}
	await (await slowResponse).finished();
	await expect(link(latest)).toHaveAttribute('aria-current', 'page');
	expect(latestReads).toBe(1);

	let requests = 0;
	await page.route(`**/api/sessions/${first}`, (route) => {
		requests++;
		return route.fulfill({ status: 404, json: { error: 'Lesson unavailable' } });
	});
	await link(first).click();
	await expect(page.getByRole('alert')).toHaveText(/Lesson unavailable/);
	expect(requests).toBe(2);
});
