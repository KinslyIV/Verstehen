import { test, expect } from '../fixtures';

test.use({
	script: 'verify/scripts/antigravity-chat.json',
	fakeAntigravity: true,
	plugins: ['antigravity-tools']
});

test('antigravity-chat', async ({ page, request }) => {
	await request.put('/api/plugins/antigravity-tools/enabled', { data: { enabled: true } });
	await page.goto('/session/new?mode=chat');
	const menuButton = page.getByRole('button', { name: 'Choose model', exact: true });
	await menuButton.click();
	const menu = page.getByLabel('Model menu');
	await menu.getByRole('button', { name: 'Google Antigravity', exact: true }).click();
	await menu.getByRole('button', { name: 'Gemini 4 Neon', exact: true }).click();
	await expect(menuButton).toHaveText(/Gemini 4 Neon/);
	await expect(menu.getByRole('button', { name: 'Set as default' })).toHaveCount(0);
	await expect(menu.getByRole('status')).toHaveCount(0);
	await page.screenshot({ path: test.info().outputPath('chat-menu.png'), animations: 'disabled' });
	await page.keyboard.press('Escape');

	// The pick belongs to Chat: switching the new session to Teach drops it.
	await page.getByTestId('kind-teach').click();
	await expect(page.getByTestId('kind-teach')).toHaveAttribute('aria-current', 'page');
	await expect(page.getByRole('button', { name: 'Choose model', exact: true })).not.toHaveText(
		/Gemini 4 Neon/
	);
	await page.getByRole('button', { name: 'Choose model', exact: true }).click();
	await expect(page.getByLabel('Model menu')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Google Antigravity', exact: true })).toHaveCount(
		0
	);
	await page.keyboard.press('Escape');
	await page.getByTestId('kind-chat').click();
	await expect(page.getByRole('button', { name: 'Choose model', exact: true })).not.toHaveText(
		/Gemini 4 Neon/
	);
	await page.getByRole('button', { name: 'Choose model', exact: true }).click();
	await page.getByLabel('Model menu').getByRole('button', { name: 'Google Antigravity' }).click();
	await page
		.getByLabel('Model menu')
		.getByRole('button', { name: 'Gemini 4 Neon', exact: true })
		.click();
	await page.keyboard.press('Escape');

	// A Chat turn runs its own loop on agy, which calls our tool and streams the replies.
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill(
			'SAY Preparing a lesson.\nCALL prepare_session {"opening_prompt": "Teach me derivatives", "title": "Derivatives"}\nSAY All done.'
		);
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/(?!new)[^/]+$/);
	await expect(page.getByText('Preparing a lesson.', { exact: true })).toBeVisible();
	await expect(page.getByTestId('prepare-session-title')).toHaveText('Derivatives');
	await expect(page.locator('p', { hasText: 'All done.' })).toBeVisible();
	await expect(page.getByRole('button', { name: 'Choose model', exact: true })).toHaveText(
		/Gemini 4 Neon/
	);
	await page.screenshot({ path: test.info().outputPath('chat-turn.png'), animations: 'disabled' });

	// A message sent while a tool is pending steers the running turn.
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('SAY Waiting.\nCALL hold_for_steer {}');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page.getByText('Waiting.', { exact: true })).toBeVisible();
	await expect
		.poll(async () => (await request.post('/api/plugins/antigravity-tools/call/status')).json())
		.toBe(true);
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('SAY Steer received.');
	const steered = page.waitForResponse((response) => response.url().endsWith('/steer'));
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	expect((await steered).ok()).toBe(true);
	await request.post('/api/plugins/antigravity-tools/call/release');
	await expect(page.locator('p', { hasText: 'Steer received.' })).toBeVisible();
	await page.screenshot({ path: test.info().outputPath('steer.png'), animations: 'disabled' });

	// A Teaching session cannot use it.
	const teach = await (
		await request.post('/api/sessions', { data: { title: 'Teaching', kind: 'teach' } })
	).json();
	await page.goto(`/session/${teach.id}`);
	await page.getByRole('button', { name: 'Choose model', exact: true }).click();
	await expect(page.getByLabel('Model menu')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Google Antigravity', exact: true })).toHaveCount(
		0
	);
	await page.screenshot({
		path: test.info().outputPath('teach-menu.png'),
		animations: 'disabled'
	});
	await page.keyboard.press('Escape');

	// Settings shows the account and its background switch.
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const dialog = page.getByTestId('settings-dialog');
	await dialog.getByRole('button', { name: 'Accounts', exact: true }).click();
	const account = dialog.getByRole('region', { name: 'Antigravity account' });
	await expect(account.getByText('Chat sessions only')).toBeVisible();
	await expect(account.getByText('Connected')).toBeVisible();
	await expect(account.getByRole('switch', { name: 'Allow background use' })).toBeChecked();
	await account.scrollIntoViewIfNeeded();
	await page.screenshot({ path: test.info().outputPath('settings.png'), animations: 'disabled' });
});
