import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page, WebSocket } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	goesOffline: true,
	expectedStatuses: [409],
	viewport: { width: 1600, height: 900 }
});

const bars = (page: Page) => page.getByTestId('top-bar');
const hiddenBars = (page: Page) => page.locator('[data-testid="top-bar"][data-hidden]');
/** The area under the main top bar: the last child of the bar's column. */
const content = (page: Page) => bars(page).first().locator('xpath=../../../../*[last()]');
const box = async (locator: ReturnType<Page['locator']>) => (await locator.boundingBox())!;

/** Every bar is hidden: both halves hide together. */
async function expectAllHidden(page: Page) {
	await expect(bars(page)).not.toHaveCount(0);
	await expect(hiddenBars(page)).toHaveCount(await bars(page).count());
}

/** Moves the pointer to the top edge, then waits for both bars to slide in. */
async function revealWithPointer(page: Page) {
	await page.mouse.move(800, 300);
	await page.mouse.move(400, 2);
	await expect(hiddenBars(page)).toHaveCount(0);
}

test('top-bar', async ({ page, request, setOffline, appendEntries, dataDirectory }, testInfo) => {
	test.setTimeout(90_000);
	const shot = (name: string) =>
		page.screenshot({ path: testInfo.outputPath(name), animations: 'disabled' });
	const resizes: string[] = [];
	const terminalSockets: WebSocket[] = [];
	page.on('websocket', (socket) => {
		if (!new URL(socket.url()).pathname.startsWith('/api/terminals/')) return;
		terminalSockets.push(socket);
		socket.on('framesent', ({ payload }) => {
			if (typeof payload === 'string' && payload.includes('"resize"')) resizes.push(payload);
		});
	});
	/** Waits until no resize frame has been sent for half a second. */
	const resizesSettled = async () => {
		let seen = -1;
		while (seen !== resizes.length) {
			seen = resizes.length;
			await page.waitForTimeout(500);
		}
		return seen;
	};

	const lesson = await createSession(request, 'Derivatives');
	await appendEntries(lesson, [
		{ kind: 'user', entry_id: 'u-1', text: 'Teach me derivatives.' },
		{
			kind: 'assistant',
			entry_id: 'a-1',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'What do you already know about slopes?' }]
		}
	]);

	// Pinned by default: 36 px bars in the main area and the right panel.
	await page.goto(`/session/${lesson}`);
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect(bars(page)).toHaveCount(2);
	for (const bar of await bars(page).all()) expect((await box(bar)).height).toBe(36);
	expect((await box(content(page))).y).toBe(36);
	await expect(page.getByTestId('top-bar-pin')).toHaveCount(0);
	await shot('lesson-pinned.png');

	// Auto-hide on: the bars leave the layout and the content takes the full height.
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await page.getByRole('switch', { name: 'Hide the top bar' }).click();
	await page.keyboard.press('Escape');
	await expectAllHidden(page);
	expect((await box(content(page))).y).toBe(0);
	expect((await box(content(page))).height).toBe(900);
	await expect(bars(page).first()).not.toBeInViewport();
	await shot('lesson-hidden.png');

	// The pointer at the top edge slides both bars over the content, which keeps its size.
	const before = await box(content(page));
	await revealWithPointer(page);
	await expect.poll(async () => (await box(bars(page).first())).y).toBe(0);
	expect(await box(content(page))).toEqual(before);
	await shot('lesson-revealed.png');
	await page.mouse.move(800, 500);
	await expectAllHidden(page);
	expect(await box(content(page))).toEqual(before);

	// A notice stays where it is: the revealed bar floats below it and nothing moves.
	await setOffline(true);
	const notice = page.getByTestId('reconnecting');
	await expect(notice).toBeVisible({ timeout: 20_000 });
	const noticeBox = await box(notice);
	expect(noticeBox.y).toBe(0);
	const underNotice = await box(content(page));
	await revealWithPointer(page);
	await expect.poll(async () => (await box(bars(page).first())).y).toBe(noticeBox.height);
	expect(await box(notice)).toEqual(noticeBox);
	expect(await box(content(page))).toEqual(underNotice);
	await shot('lesson-notice-revealed.png');
	await page.mouse.move(800, 500);
	await expectAllHidden(page);
	expect(await box(notice)).toEqual(noticeBox);
	await setOffline(false);
	await expect(notice).toHaveCount(0, { timeout: 30_000 });
	expect(await box(content(page))).toEqual(before);

	// A rename the server refuses shows its reason under the field, and the bar stays open.
	await page.route(`**/api/sessions/${lesson}`, (route) =>
		route.request().method() === 'PATCH'
			? route.fulfill({ status: 409, json: { error: 'That title is already taken.' } })
			: route.fallback()
	);
	await revealWithPointer(page);
	const header = bars(page).first();
	await header.getByRole('button', { name: 'Derivatives', exact: true }).click();
	await header.getByRole('textbox', { name: 'Session title' }).fill('Integrals');
	await page.keyboard.press('Enter');
	const failure = page.getByRole('alert');
	await expect(failure).toContainText('already taken');
	const field = await box(header.getByRole('textbox', { name: 'Session title' }));
	expect((await box(failure)).y).toBeGreaterThanOrEqual(field.y + field.height);
	await page.mouse.move(800, 500);
	await page.waitForTimeout(600);
	await expect(hiddenBars(page)).toHaveCount(0);
	expect(await box(content(page))).toEqual(before);
	await shot('lesson-rename-failed.png');
	await page.unroute(`**/api/sessions/${lesson}`);
	await header.getByRole('textbox', { name: 'Session title' }).click();
	await page.keyboard.press('Escape');
	await page.mouse.move(800, 500);
	await expectAllHidden(page);

	// Keyboard focus reaches the hidden bar and reveals it.
	await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
	for (let step = 0; step < 80; step++) {
		await page.keyboard.press('Tab');
		if (await page.evaluate(() => !!document.activeElement?.closest('[data-testid="top-bar"]')))
			break;
	}
	await expect(hiddenBars(page)).toHaveCount(0);
	expect(await box(content(page))).toEqual(before);
	await page.getByTestId('top-bar-pin').focus();
	await page.mouse.click(800, 500);
	await expectAllHidden(page);

	// The choice is kept: a Code session opens with the bar hidden.
	const workspace = resolve(dataDirectory, 'workspace');
	await mkdir(workspace);
	const created = await page.request.post('/api/code/sessions', { data: { folder: workspace } });
	expect(created.status()).toBe(200);
	const code: string = (await created.json()).id;
	await page.goto(`/session/${code}`);
	const pane = page.locator('[data-terminal-pane]').first();
	await expectPrompt(pane, 'workspace');
	await expectAllHidden(page);
	const screen = page.locator('.xterm-screen').first();
	await expect.poll(async () => (await box(screen)).height).toBeGreaterThan(300);
	const terminal = await box(screen);
	expect(terminalSockets).toHaveLength(1);
	await pane.evaluate((element) => {
		(window as unknown as { terminalPane: Element }).terminalPane = element;
	});
	const resizesBefore = await resizesSettled();
	await shot('code-hidden.png');

	// Revealing it and hiding it again sends the terminal no resize.
	await revealWithPointer(page);
	await shot('code-revealed.png');
	expect(await box(screen)).toEqual(terminal);
	await page.getByTestId('code-add-tab').click();
	await expect(page.getByTestId('code-add-agent-shell')).toBeVisible();
	await page.mouse.move(800, 600);
	await page.waitForTimeout(600);
	await expect(hiddenBars(page)).toHaveCount(0);
	await shot('code-menu-open.png');
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('code-add-agent-shell')).toHaveCount(0);
	await pane.click();
	await expectAllHidden(page);
	expect(await box(screen)).toEqual(terminal);
	await resizesSettled();
	expect(resizes).toHaveLength(resizesBefore);

	// The Settings switch brings the bar back into the layout; the terminal resizes exactly once.
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const hide = page.getByRole('switch', { name: 'Hide the top bar' });
	await expect(hide).toBeChecked();
	await shot('settings-switch.png');
	await hide.click();
	await expect(hide).not.toBeChecked();
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('top-bar-pin')).toHaveCount(0);
	await expect(hiddenBars(page)).toHaveCount(0);
	await expect(bars(page)).toHaveCount(2);
	for (const bar of await bars(page).all()) expect((await box(bar)).height).toBe(36);
	await expect.poll(async () => (await box(screen)).height).toBeLessThan(terminal.height);
	await expect.poll(() => resizes.length).toBe(resizesBefore + 1);
	await resizesSettled();
	expect(resizes).toHaveLength(resizesBefore + 1);
	await shot('code-pinned.png');

	// Throughout, it was the same terminal element on the same connection.
	expect(
		await pane.evaluate(
			(element) => element === (window as unknown as { terminalPane: Element }).terminalPane
		)
	).toBe(true);
	expect(terminalSockets).toHaveLength(1);
	expect(terminalSockets[0].isClosed()).toBe(false);
});
