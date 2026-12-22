import { test, expect } from '../fixtures';
import { createSession } from '../compaction';

test.use({ script: 'verify/scripts/health.json' });

test('shell-layout', async ({ page, request }) => {
	await page.goto('/');
	const response = await page.request.get('/api/health');
	expect(response.status()).toBe(200);
	expect(await response.json()).toEqual({ status: 'ok' });
	await expect(page.locator('html')).toHaveClass(/dark/);
	await expect(page.getByRole('heading', { name: 'New session' })).toBeVisible();
	await expect(
		page.getByText(
			'Start with a topic. Your tutor will ask what you already know, then build a lesson.'
		)
	).toBeVisible();
	await expect(page.locator('[aria-placeholder="What do you want to learn?"]')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
	await expect(page.getByText('No sessions yet')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('lesson-dark.png'),
		animations: 'disabled'
	});

	await page.getByRole('button', { name: 'Toggle Sidebar' }).click();
	await expect(page.locator('[data-slot="sidebar"]')).toHaveAttribute('data-state', 'collapsed');
	const collapsedAtOnce = await page.evaluate(() => {
		const container = document.querySelector('[data-slot="sidebar-container"]')!;
		const gap = document.querySelector('[data-slot="sidebar-gap"]')!;
		return {
			right: container.getBoundingClientRect().right,
			gapWidth: gap.getBoundingClientRect().width,
			transitions:
				getComputedStyle(container).transitionDuration + getComputedStyle(gap).transitionDuration
		};
	});
	expect(collapsedAtOnce).toEqual({ right: 0, gapWidth: 0, transitions: '0s0s' });
	await page.screenshot({
		path: test.info().outputPath('sidebar-collapsed.png'),
		animations: 'disabled'
	});
	await expect(page.getByRole('heading', { name: 'New session' })).toBeVisible();
	await expect(page.locator('[aria-placeholder="What do you want to learn?"]')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
	await page.getByRole('button', { name: 'Toggle Sidebar' }).click();
	await expect(page.locator('[data-slot="sidebar"]')).toHaveAttribute('data-state', 'expanded');

	const id = await createSession(request, 'First lesson');
	await page.goto(`/session/${id}`);
	const shortcut = page.getByRole('button', { name: 'Open Files', exact: true });
	await shortcut.press('Enter');
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await expect(panel.getByRole('tab', { name: 'Files' })).toHaveAttribute('aria-selected', 'true');
	await expect(panel.getByRole('tab', { name: 'Files' })).toBeFocused();
	await expect(panel.getByRole('tab', { name: 'Activity' })).toHaveCount(0);
	await expect(panel.getByTestId('files-empty')).toBeVisible();
	await panel.getByTestId('move-to-main').click();
	await expect(page.getByTestId('main-tab-screen').getByTestId('files-empty')).toBeVisible();
	await expect(page.getByTestId('main-tab-badge')).toHaveText('Files');
	await expect(panel.getByRole('tab', { name: 'Notes' })).toHaveAttribute('aria-selected', 'true');
	await page.screenshot({
		path: test.info().outputPath('files-in-main-notes-right.png'),
		animations: 'disabled'
	});
	await page.getByTestId('main-return-lesson').click();
	await expect(page.getByTestId('main-tab-screen')).toHaveCount(0);
	await panel.getByRole('tab', { name: 'Plan' }).click();
	await expect(panel.getByRole('tabpanel', { name: 'Plan' })).toContainText('opening questions');
	await page.getByRole('button', { name: 'Toggle right panel' }).press('Enter');
	await expect(shortcut).toBeFocused();
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await page.goto('/');
	// A long session list scrolls inside the sidebar with one compact line per session.
	const longTitle = 'A very long session title about derivatives, limits, and the geometry';
	for (let index = 0; index < 30; index++)
		await createSession(
			request,
			index === 0 ? `${longTitle} of secant lines` : `Session ${index + 1}`
		);
	await page.reload();
	const list = page.locator('[data-slot="sidebar-content"]');
	const longRow = page.getByRole('link', { name: new RegExp(longTitle) });
	await expect(longRow).toBeVisible();
	await expect(longRow).toHaveAttribute('title', new RegExp(`^${longTitle}`));
	const rowBox = (await longRow.boundingBox())!;
	expect(rowBox.height).toBeLessThanOrEqual(36);
	const sidebarBox = (await list.boundingBox())!;
	expect(rowBox.x + rowBox.width).toBeLessThanOrEqual(sidebarBox.x + sidebarBox.width);
	expect(await list.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(true);
	const scrollbarWidth = await page.evaluate(() => {
		const rules = [...document.styleSheets].flatMap((sheet) => [...sheet.cssRules]);
		const inner = rules.flatMap((rule) =>
			rule instanceof CSSMediaRule ? [...rule.cssRules] : [rule]
		);
		const rule = inner.find(
			(item) => item instanceof CSSStyleRule && item.selectorText === '::-webkit-scrollbar'
		) as CSSStyleRule | undefined;
		return rule?.style.width;
	});
	expect(scrollbarWidth).toBe('6px');
	await page.getByTestId('session-search').focus();
	await page.keyboard.press('Tab');
	await expect(page.getByTestId('sidebar-add-folder')).toBeFocused();
	await page.keyboard.press('Tab');
	await expect(page.getByTestId('session-kind-filter')).toBeFocused();
	await page.keyboard.press('Shift+Tab');
	await expect(page.getByTestId('sidebar-add-folder')).toBeFocused();
	await page.keyboard.press('Shift+Tab');
	await expect(page.getByTestId('session-search')).toBeFocused();
	await page.screenshot({
		path: test.info().outputPath('session-list-long.png'),
		animations: 'disabled'
	});
	await list.evaluate((element) => element.scrollTo({ top: element.scrollHeight }));
	await longRow.hover();
	await page.screenshot({
		path: test.info().outputPath('session-list-scrolled.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: new RegExp(`More actions for ${longTitle}`) }).click();
	await expect(page.getByRole('menuitem', { name: 'Rename' })).toBeVisible();
	await page.keyboard.press('Escape');
	await expect(page.getByRole('menuitem', { name: 'Rename' })).toHaveCount(0);
	await page.goto('/settings');
	await page.getByRole('button', { name: 'Light', exact: true }).click();
	await page.goto('/');
	await expect(page.locator('html')).not.toHaveClass(/dark/);
	await page.getByRole('button', { name: 'Choose session type' }).click();
	await expect(page.getByRole('menuitem', { name: 'Code', exact: true })).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('session-list-light.png'),
		animations: 'disabled'
	});
});
