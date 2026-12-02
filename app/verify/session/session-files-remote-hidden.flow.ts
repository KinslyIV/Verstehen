import { test, expect } from '../fixtures';

test.use({
	script: 'verify/scripts/session-files-remote-hidden.json',
	client: 'remote',
	expectedStatuses: [401]
});

test('session-files-remote-hidden', async ({
	page,
	baseURL,
	serverAdmin,
	appendEntries,
	allowTeardownAborts
}, testInfo) => {
	const admin = { authorization: `Bearer ${serverAdmin.token}` };
	const created = await page.request.post('/api/sessions', {
		headers: admin,
		data: { title: 'Cited lecture' }
	});
	expect(created.ok()).toBe(true);
	const { id } = await created.json();
	await appendEntries(id, [
		{
			kind: 'user',
			text: 'Why does this limit matter?',
			references: [
				{
					path: '/home/learner/courses/lecture.pdf',
					name: 'lecture.pdf',
					page: 3,
					quote: 'The limit of the difference quotient defines the derivative.'
				}
			]
		},
		{
			kind: 'assistant',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'It turns average slopes into an instantaneous slope.' }]
		}
	]);

	const { code } = await (
		await page.request.post('/api/auth/pairing-code', { headers: admin })
	).json();
	await page.goto('/pair');
	await page.getByLabel('Server address').fill(new URL(baseURL ?? '').host);
	await page.getByLabel('Pairing code').fill(code);
	const refreshed = page.waitForResponse((response) =>
		response.url().endsWith('/api/models/refresh')
	);
	await page.getByRole('button', { name: 'Pair' }).click();
	await expect(page).toHaveURL(/\/$/);
	await refreshed;

	await allowTeardownAborts(['/api/sync/status'], () => page.goto(`/session/${id}`));
	await expect(page.getByText('It turns average slopes', { exact: false })).toBeVisible();
	const citation = page.getByTestId('message-reference');
	await expect(citation).toHaveCount(1);
	await expect(citation).toContainText('lecture.pdf');
	await expect(citation).toContainText('p. 3');
	await expect(citation).toContainText('difference quotient');
	await expect(citation.evaluate((element) => element.tagName)).resolves.toBe('DIV');
	await expect(page.locator('button[data-testid="message-reference"]')).toHaveCount(0);

	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect(page.getByRole('tab', { name: 'Plan' })).toBeVisible();
	await expect(page.getByRole('tab', { name: 'Files' })).toHaveCount(0);
	await expect(page.getByTestId('files-panel')).toHaveCount(0);
	await page.screenshot({
		path: testInfo.outputPath('files-remote-readonly.png'),
		animations: 'disabled'
	});
});
