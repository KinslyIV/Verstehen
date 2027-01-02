import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page, WebSocket } from '@playwright/test';
import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { openFilesTab } from '../files';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeFolderPicker: 'temp',
	goesOffline: true,
	expectedStatuses: [409],
	viewport: { width: 1600, height: 900 }
});

const bars = (page: Page) => page.getByTestId('top-bar');
const sidebar = (page: Page) => page.locator('[data-slot="sidebar"]');
const sidebarBox = async (page: Page) =>
	(await page.locator('[data-slot="sidebar-container"]').boundingBox())!;
const hiddenBars = (page: Page) => page.locator('[data-testid="top-bar"][data-hidden]');
/** The area under the main top bar: the last child of the bar's column. */
const content = (page: Page) => bars(page).first().locator('xpath=../../../../*[last()]');
const box = async (locator: ReturnType<Page['locator']>) => (await locator.boundingBox())!;

/** The sidebar and every bar are hidden: the two edges hide separately, but all of it is out of sight. */
async function expectAllHidden(page: Page) {
	await expect(bars(page)).not.toHaveCount(0);
	await expect(hiddenBars(page)).toHaveCount(await bars(page).count());
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'hidden');
}

/** Moves the pointer to the top edge, then waits for both bars to slide in. The sidebar stays out. */
async function revealWithPointer(page: Page) {
	await page.mouse.move(800, 300);
	await page.mouse.move(400, 2);
	await expect(hiddenBars(page)).toHaveCount(0);
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'hidden');
}

/** Moves the pointer to the left edge, then waits for the sidebar to slide in. The bars stay out. */
async function revealSidebarWithPointer(page: Page) {
	await page.mouse.move(800, 300);
	await page.mouse.move(1, 400);
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await expect.poll(async () => (await sidebarBox(page)).x).toBe(0);
	await expect(hiddenBars(page)).toHaveCount(await bars(page).count());
}

test('compact-mode', async ({
	page,
	request,
	setOffline,
	appendEntries,
	dataDirectory
}, testInfo) => {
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
	await expect(sidebar(page)).not.toHaveAttribute('data-floating');
	expect((await sidebarBox(page)).x).toBe(0);
	expect((await box(content(page))).x).toBeGreaterThan(200);
	await shot('lesson-pinned.png');

	// Ctrl+B is bold in Notes: it leaves the sidebar alone, with the sidebar pinned and in compact mode.
	await mkdir(resolve(dataDirectory, 'notes'), { recursive: true });
	await writeFile(resolve(dataDirectory, 'notes', 'inbox.md'), 'Slopes are rates of change.\n');
	await openFilesTab(page);
	await page.getByRole('tab', { name: 'Notes' }).click();
	await page
		.getByTestId('notes-tree')
		.getByRole('button', { name: 'inbox.md', exact: true })
		.click();
	const note = page.getByTestId('note-editor').locator('.ProseMirror');
	await note.click();
	await page.keyboard.press('Control+a');
	await page.keyboard.press('Control+b');
	await expect(note.locator('strong')).toContainText('Slopes are rates of change.');
	await expect(sidebar(page)).toHaveAttribute('data-state', 'expanded');
	expect((await sidebarBox(page)).x).toBe(0);

	// Compact mode on: the sidebar and the bars leave the layout and the content takes the whole window.
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await page.getByRole('switch', { name: 'Compact mode' }).click();
	await page.keyboard.press('Escape');
	await expectAllHidden(page);
	expect((await box(content(page))).x).toBe(0);
	expect((await box(content(page))).y).toBe(0);
	expect((await box(content(page))).height).toBe(900);
	await expect(bars(page).first()).not.toBeInViewport();
	await expect.poll(async () => (await sidebarBox(page)).x).toBeLessThan(0);
	await expect
		.poll(async () => (await sidebarBox(page)).x + (await sidebarBox(page)).width)
		.toBeLessThanOrEqual(0);
	expect(await page.evaluate(() => document.cookie)).not.toContain('sidebar_state');
	await shot('lesson-hidden.png');

	await note.click();
	await page.keyboard.press('Control+a');
	await page.keyboard.press('Control+b');
	await expect(note.locator('strong')).toHaveCount(0);
	await page.waitForTimeout(500);
	await expectAllHidden(page);

	// The pointer at the top edge slides both bars over the content, which keeps its size.
	const before = await box(content(page));
	await revealWithPointer(page);
	await expect.poll(async () => (await box(bars(page).first())).y).toBe(0);
	expect(await box(content(page))).toEqual(before);
	await shot('lesson-revealed.png');
	await page.mouse.move(800, 500);
	await expectAllHidden(page);
	expect(await box(content(page))).toEqual(before);

	// The left edge slides in only the sidebar, over the content, which keeps its size.
	await revealSidebarWithPointer(page);
	expect(await box(content(page))).toEqual(before);
	await shot('sidebar-revealed.png');
	await page.mouse.move(800, 500);
	await expectAllHidden(page);
	expect(await box(content(page))).toEqual(before);

	// The top-left corner belongs to the top edge, which never opens the bars over the revealed sidebar.
	await page.mouse.move(800, 300);
	await page.mouse.move(1, 1);
	await expect(hiddenBars(page)).toHaveCount(0);
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'hidden');
	await page.mouse.move(800, 500);
	await expectAllHidden(page);
	await page.keyboard.press('Control+b');
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await page.mouse.move(100, 1);
	await page.waitForTimeout(500);
	await expect(hiddenBars(page)).toHaveCount(await bars(page).count());
	await shot('sidebar-keyboard-revealed.png');
	await page.keyboard.press('Control+b');
	await expectAllHidden(page);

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

	// The sidebar stays while a menu or dialog it opened is open, and while a field in it is edited.
	await revealSidebarWithPointer(page);
	await sidebar(page)
		.getByRole('link', { name: /Derivatives/ })
		.click({ button: 'right' });
	await expect(page.getByRole('menuitem', { name: 'Delete' })).toBeVisible();
	await page.mouse.move(1300, 500);
	await page.waitForTimeout(600);
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await shot('sidebar-menu-open.png');
	await page.getByRole('menuitem', { name: 'Delete' }).click();
	await expect(page.getByTestId('delete-session-dialog')).toBeVisible();
	await page.mouse.move(1300, 500);
	await page.waitForTimeout(600);
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await shot('sidebar-dialog-open.png');
	await page.getByTestId('delete-cancel').click();
	await page.mouse.move(800, 500);
	await expectAllHidden(page);
	await page.keyboard.press('Control+Shift+f');
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await expect(page.getByTestId('session-search')).toBeFocused();
	await page.keyboard.type('Deriv');
	await page.mouse.move(800, 500);
	await page.waitForTimeout(600);
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await shot('sidebar-search.png');
	await page.keyboard.press('Escape');
	await page.keyboard.press('Escape');
	await expectAllHidden(page);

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

	// Keyboard focus reaches the hidden sidebar and the hidden bar, and reveals each.
	await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
	await page.keyboard.press('Tab');
	await expect(sidebar(page)).toHaveAttribute('data-floating', 'revealed');
	await expect(hiddenBars(page)).toHaveCount(await bars(page).count());
	await shot('sidebar-tab-focus.png');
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

	// The choice is kept: a Code session opens in compact mode.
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

	// Revealing the bars or the sidebar and hiding them again sends the terminal no resize.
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
	await revealSidebarWithPointer(page);
	expect(await box(screen)).toEqual(terminal);
	await shot('code-sidebar-revealed.png');
	await page.mouse.move(800, 600);
	await expectAllHidden(page);
	await resizesSettled();
	expect(resizes).toHaveLength(resizesBefore);

	// Ctrl+B belongs to the terminal: it reaches the program and leaves the sidebar alone.
	await pane.click();
	await page.keyboard.type('cat -v');
	await page.keyboard.press('Enter');
	await page.keyboard.press('Control+b');
	await expect(pane).toContainText('^B');
	await page.keyboard.press('Control+c');
	await page.waitForTimeout(500);
	await expectAllHidden(page);
	expect(resizes).toHaveLength(resizesBefore);

	// The Settings switch brings the sidebar and the bars back into the layout; the terminal resizes exactly once.
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const hide = page.getByRole('switch', { name: 'Compact mode' });
	await expect(hide).toBeChecked();
	await shot('settings-switch.png');
	await hide.click();
	await expect(hide).not.toBeChecked();
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('top-bar-pin')).toHaveCount(0);
	await expect(hiddenBars(page)).toHaveCount(0);
	await expect(bars(page)).toHaveCount(2);
	for (const bar of await bars(page).all()) expect((await box(bar)).height).toBe(36);
	await expect(sidebar(page)).not.toHaveAttribute('data-floating');
	expect((await sidebarBox(page)).x).toBe(0);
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
