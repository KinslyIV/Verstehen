import { test, expect } from '../fixtures';
import { askSideQuestion, startTaughtLesson } from '../side-chat';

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

test.describe('tablet rotation', () => {
	test.use({
		script: 'verify/scripts/side-chat-delivery.json',
		viewport: { width: 800, height: 1280 },
		hasTouch: true,
		isMobile: true
	});

	test('tablet-rotation-preserves-drafts', async ({ page }) => {
		await startTaughtLesson(page, 'A derivative describes how quickly');
		const input = page.getByRole('textbox', { name: 'What do you want to learn?' });
		await input.fill('My lesson draft');

		const toggle = page.getByRole('button', { name: 'Toggle right panel' });
		if (!(await page.getByRole('tab', { name: 'Side chat' }).isVisible())) await toggle.tap();
		await page.getByRole('tab', { name: 'Side chat' }).tap();
		const side = page.getByTestId('side-thread-input');
		await side.fill('My side draft');

		for (const [width, height] of [
			[800, 1280],
			[1280, 800],
			[1024, 768],
			[768, 1024],
			[800, 1280]
		]) {
			await page.setViewportSize({ width, height });
			expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
				width
			);
			await expect(input).toHaveText('My lesson draft');
			await expect(side).toHaveText('My side draft');
			await expect(input).toBeInViewport({ ratio: 1 });
			await expect(side).toBeInViewport({ ratio: 1 });
			if (width === 800 || width === 1280) {
				await page.screenshot({
					path: test.info().outputPath(`tablet-split-${width}.png`),
					animations: 'disabled'
				});
			}
		}

		await askSideQuestion(page, 'What does instantaneous mean?');
		await expect(page.getByTestId('side-helper-message')).toContainText(
			'slope of the tangent line'
		);
		await toggle.tap();
		await expect(input).toHaveText('My lesson draft');
		await page.getByRole('button', { name: 'Toggle Sidebar' }).tap();
		await expect(page.getByRole('link', { name: 'Settings' })).toBeVisible();
	});
});
