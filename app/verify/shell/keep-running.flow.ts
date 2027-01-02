import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/health.json' });

test('keep-running', async ({ page }) => {
	await page.goto('/settings');
	await expect(page.getByRole('heading', { name: 'Appearance', exact: true })).toBeVisible();
	// A browser-only server cannot run in the background, so Settings offers no switch.
	await expect(page.getByTestId('keep-running')).toBeHidden();

	// The desktop's backend is stood in for here: the flow server has no window process or tray.
	const status = {
		available: true,
		keep_running: false,
		tray: 'off',
		unfinished: [] as string[],
		quit_pending: false
	};
	await page.route('**/api/background', async (route) => {
		if (route.request().method() === 'PUT') {
			status.keep_running = route.request().postDataJSON().keep_running;
			status.tray = status.keep_running ? 'missing' : 'off';
		}
		await route.fulfill({ json: status });
	});
	await page.route('**/api/background/quit', async (route) => {
		const method = route.request().method();
		const mode = method === 'POST' ? route.request().postDataJSON().mode : null;
		status.quit_pending = mode === 'when-finished';
		await route.fulfill({ json: status });
	});
	await page.reload();

	const section = page.getByTestId('keep-running');
	const keep = section.getByRole('switch', { name: 'Keep running in the background' });
	await expect(keep).not.toBeChecked();
	await keep.click();
	await expect(keep).toBeChecked();
	await expect(section.getByText('No tray was found on this desktop.')).toBeVisible();
	await section.scrollIntoViewIfNeeded();
	await page.screenshot({
		path: test.info().outputPath('keep-running-no-tray.png'),
		animations: 'disabled'
	});

	status.unfinished = ['a reply'];
	await page.evaluate(() => window.dispatchEvent(new Event('verstehen:background-changed')));
	await section.getByRole('button', { name: 'Quit Verstehen completely' }).click();
	await expect(section.getByText('Still working: a reply')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('keep-running-busy.png'),
		animations: 'disabled'
	});
	await section.getByRole('button', { name: 'Quit when finished' }).click();
	await expect(section.getByText('Quitting when finished: a reply')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('keep-running-pending.png'),
		animations: 'disabled'
	});
	await section.getByRole('button', { name: "Don't quit" }).click();
	await expect(section.getByText('No tray was found on this desktop.')).toBeVisible();

	await keep.click();
	await expect(keep).not.toBeChecked();
	await expect(section.getByText('No tray was found on this desktop.')).toBeHidden();
});
