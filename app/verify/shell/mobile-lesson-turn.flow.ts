import { test, expect } from '../fixtures';

test.use({
	script: 'verify/scripts/model-menu.json',
	viewport: { width: 360, height: 780 },
	hasTouch: true,
	isMobile: true
});

test('mobile-lesson-turn', async ({ page }) => {
	const overflow = () =>
		page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
	await page.goto('/');
	await expect(page.getByTestId('phone-heading')).toHaveText('New session');
	expect(await overflow()).toBeLessThanOrEqual(0);
	const newSession = page.getByRole('link', { name: 'New session', exact: true });
	await expect(newSession).toBeHidden();

	await page.getByRole('button', { name: 'Toggle Sidebar' }).tap();
	await expect(newSession).toBeVisible();
	await page.screenshot({ path: test.info().outputPath('drawer.png'), animations: 'disabled' });
	await page.getByRole('button', { name: 'Choose session type' }).tap();
	await page.getByRole('menuitem', { name: 'Teaching', exact: true }).tap();
	await expect(newSession).toBeHidden();
	await expect(page.getByTestId('kind-teach')).toHaveAttribute('aria-current', 'page');

	await page.getByRole('button', { name: 'Choose model', exact: true }).tap();
	const menu = page.getByLabel('Model menu');
	await expect(menu).toBeVisible();
	const box = (await menu.boundingBox())!;
	expect(box.x).toBeGreaterThanOrEqual(0);
	expect(box.x + box.width).toBeLessThanOrEqual(360);
	await page.screenshot({ path: test.info().outputPath('model-menu.png'), animations: 'disabled' });
	await page.keyboard.press('Escape');

	const input = page.getByRole('textbox', { name: 'What do you want to learn?' });
	await input.fill('Understanding derivatives');
	const send = page.getByRole('button', { name: 'Send', exact: true });
	expect((await send.boundingBox())!.height).toBeGreaterThanOrEqual(40);
	await send.tap();
	await expect(page).toHaveURL(/\/session\/[^/]+$/);
	await expect(
		page.getByText('The derivative is the rate of change.', { exact: true })
	).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
	expect(await overflow()).toBeLessThanOrEqual(0);
	const composer = (await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.boundingBox())!;
	expect(composer.y + composer.height).toBeLessThanOrEqual(780);
	await page.screenshot({ path: test.info().outputPath('turn.png'), animations: 'disabled' });

	await page.getByRole('button', { name: 'Side chat', exact: true }).tap();
	const sideScreen = page.getByTestId('phone-tab-screen');
	const sideInput = page.getByTestId('side-thread-input');
	await expect(sideScreen).toBeVisible();
	await expect(sideInput).toBeVisible();
	const sideBox = (await sideInput.boundingBox())!;
	expect(sideBox.y + sideBox.height).toBeLessThanOrEqual(780);
	const sideHitInside = await page.evaluate(
		({ x, y }) => {
			const screen = document.querySelector('[data-testid="phone-tab-screen"]');
			const hit = document.elementFromPoint(x, y);
			return !!screen && !!hit && screen.contains(hit);
		},
		{ x: sideBox.x + sideBox.width / 2, y: sideBox.y + sideBox.height / 2 }
	);
	expect(sideHitInside).toBe(true);
	await sideInput.tap();
	await sideInput.fill('What does instantaneous mean?');
	await page.screenshot({ path: test.info().outputPath('side-chat.png'), animations: 'disabled' });
	await page.getByTestId('phone-lesson').tap();
	await expect(sideScreen).toBeHidden();
});

test.describe('on a tablet', () => {
	test.use({
		script: 'verify/scripts/model-menu.json',
		viewport: { width: 800, height: 1280 },
		hasTouch: true,
		isMobile: true
	});

	test('tablet-sidebar-drawer', async ({ page }) => {
		for (const cookieValue of ['true', 'false'] as const) {
			await page.goto('/');
			await page.evaluate((value) => {
				document.cookie = `sidebar_state=${value}; path=/`;
			}, cookieValue);
			await page.reload();

			const headerTrigger = page.locator('main header [data-slot="sidebar-trigger"]');
			await expect(headerTrigger).toBeVisible();
			expect(await headerTrigger.getAttribute('aria-expanded')).toBeNull();
			await headerTrigger.tap();
			const settingsLink = page.getByRole('link', { name: 'Settings' });
			await expect(settingsLink).toBeVisible();
			const drawerTrigger = page.locator(
				'[data-slot="sidebar"][data-mobile="true"] [data-slot="sidebar-header"] [data-slot="sidebar-trigger"]'
			);
			await expect(drawerTrigger).toBeVisible();
			if (cookieValue === 'true') {
				await page.screenshot({
					path: test.info().outputPath('tablet-drawer.png'),
					animations: 'disabled'
				});
			}
			await drawerTrigger.tap();
			await expect(settingsLink).toBeHidden();
		}

		// Also verify Toggle Sidebar stays visible inside a lesson on tablet.
		await page.getByRole('textbox', { name: 'What do you want to learn?' }).fill('Derivatives');
		await page.getByRole('button', { name: 'Send', exact: true }).tap();
		await expect(page).toHaveURL(/\/session\/[^/]+$/);
		await expect(page.locator('main header [data-slot="sidebar-trigger"]')).toBeVisible();
	});
});
