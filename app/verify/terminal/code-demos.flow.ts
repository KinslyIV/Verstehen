import { chmod, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { useDemoBrowser } from '../jobs';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeAgents: true,
	fakeFolderPicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

type SeedCodeDemos = (sessionId: string, demos: { title: string; html: string }[]) => Promise<void>;

const page_ = (title: string, body: string) =>
	`<!doctype html><html><head><title>${title}</title></head><body style="margin:0;padding:24px;font-family:sans-serif;background:#fff;color:#111">` +
	`<h2 id="heading">${title}</h2>${body}</body></html>`;
const SLOPE = page_(
	'Slope',
	'<label>x <input id="x" type="range" min="0" max="4" value="2"></label><p id="out">slope = 4.00</p>' +
		"<script>x.oninput=()=>out.textContent='slope = '+(x.value*2).toFixed(2)</script>"
);
const AREA = page_('Area', '<p id="out">area = 12</p>');
const BROKEN_AREA = AREA.replace('</body>', "<script>console.error('area boom')</script></body>");
const SPY = page_(
	'Offline',
	'<p id="out">saved without a check</p><pre id="spy"></pre>' +
		'<script>let parentRead="readable";try{parent.location.href}catch{parentRead="blocked"}' +
		'spy.textContent=JSON.stringify({href:location.href,base:document.baseURI,' +
		'referrer:document.referrer,parent:parentRead,' +
		'entries:performance.getEntries().map(e=>e.name)})</script>'
);
const NEW_FUNCTION = page_('Eval', '<script>new Function("return 1")()</script>');
const HTTP_SCRIPT = page_('Http', '<script src="http://example.invalid/lib.js"></script>');
const LOCAL_STORAGE = page_('Storage', '<script>localStorage.getItem("k")</script>');

async function setDemoBrowser(request: Page['request'], path: string) {
	const settings = await (await request.get('/api/settings')).json();
	delete settings.file_access_error;
	const saved = await request.put('/api/settings', { data: { ...settings, demo_browser: path } });
	expect(saved.ok()).toBe(true);
}

/** A Code session with a fake agent in its terminal; `showDemo` has the agent call `show_demo`. */
async function startCodeSession(
	{
		page,
		dataDirectory,
		seedCodeDemos
	}: { page: Page; dataDirectory: string; seedCodeDemos: SeedCodeDemos },
	seeded: { title: string; html: string }[] = []
) {
	const workspace = resolve(dataDirectory, 'workspace');
	await mkdir(workspace);
	const created = await page.request.post('/api/code/sessions', { data: { folder: workspace } });
	expect(created.status()).toBe(200);
	const sessionId: string = (await created.json()).id;
	if (seeded.length > 0) await seedCodeDemos(sessionId, seeded);

	await page.goto(`/session/${sessionId}`);
	await expectPrompt(page.locator('[data-terminal-pane]').first(), 'workspace');
	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-claude').click();
	const agent = page.locator('[data-terminal-pane]').first();
	await expect(agent).toContainText('hook called');

	const answerFile = resolve(workspace, '.fake-demo-answer.json');
	let calls = 0;
	/** `whileWaiting` runs once the demo command is sent, e.g. to leave the session before it arrives. */
	async function showDemo(args: Record<string, string>, whileWaiting?: () => Promise<void>) {
		await rm(answerFile, { force: true });
		const file = resolve(dataDirectory, `demo-${calls++}.json`);
		await writeFile(file, JSON.stringify(args));
		await agent.click();
		await page.keyboard.type(`demo ${file}`);
		await page.keyboard.press('Enter');
		await whileWaiting?.();
		await expect
			.poll(() => readFile(answerFile, 'utf8').catch(() => ''), { timeout: 20_000 })
			.not.toBe('');
		const answer = JSON.parse(await readFile(answerFile, 'utf8'));
		return { error: answer.isError as boolean, text: answer.content[0].text as string };
	}
	return { sessionId, showDemo };
}

const demosTab = (page: Page) =>
	page.getByRole('complementary').getByRole('tab', { name: 'Demos', exact: true });
const filesTab = (page: Page) =>
	page.getByRole('complementary').getByRole('tab', { name: 'Files', exact: true });
const toggleOf = (page: Page) => page.getByRole('button', { name: 'Toggle right panel' });
const shot = (page: Page | Locator, path: string) =>
	page.screenshot({ path, animations: 'disabled' });

async function openDemos(page: Page) {
	await toggleOf(page).click();
	await demosTab(page).click();
}

test('code-demos', async ({ page, request, dataDirectory, seedCodeDemos }, testInfo) => {
	await useDemoBrowser(request);
	const { showDemo } = await startCodeSession({ page, dataDirectory, seedCodeDemos });

	const toggle = toggleOf(page);
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	const first = await showDemo({ title: 'Slope', html: SLOPE });
	expect(first.error).toBe(false);
	expect(first.text).toContain('passed');
	await expect(toggle).toHaveAttribute('aria-expanded', 'true');
	await expect(demosTab(page)).toHaveAttribute('aria-selected', 'true');
	expect(
		await page.evaluate(() => document.activeElement?.closest('[data-terminal-pane]') !== null)
	).toBe(true);
	const frame = page.frameLocator('[data-testid="demo-iframe"]');
	await expect(page.getByTestId('demo-iframe')).toHaveAttribute('sandbox', 'allow-scripts');
	await expect(frame.locator('#out')).toHaveText('slope = 4.00');
	await frame.locator('#x').fill('3');
	await expect(frame.locator('#out')).toHaveText('slope = 6.00');
	await shot(page, testInfo.outputPath('demos-opened.png'));

	await filesTab(page).click();
	await expect(page.getByTestId('demos-dot')).toHaveCount(0);
	const second = await showDemo({ title: 'Area', html: AREA });
	expect(second.error).toBe(false);
	await expect(page.getByTestId('demos-dot')).toBeVisible();
	await expect(filesTab(page)).toHaveAttribute('aria-selected', 'true');
	expect(
		await page.evaluate(() => document.activeElement?.closest('[data-terminal-pane]') !== null)
	).toBe(true);
	await shot(page, testInfo.outputPath('demos-dot.png'));
	await demosTab(page).click();
	await expect(page.getByTestId('demos-dot')).toHaveCount(0);
	await expect(page.getByTestId('demo-chooser')).toContainText('Area');
	await expect(frame.locator('#out')).toHaveText('area = 12');
});

test('code-demos-failed-check', async ({
	page,
	request,
	dataDirectory,
	seedCodeDemos
}, testInfo) => {
	await useDemoBrowser(request);
	const { showDemo } = await startCodeSession({ page, dataDirectory, seedCodeDemos }, [
		{ title: 'Slope', html: SLOPE },
		{ title: 'Area', html: AREA }
	]);
	await openDemos(page);
	const frame = page.frameLocator('[data-testid="demo-iframe"]');
	await expect(page.getByTestId('demo-chooser')).toContainText('Area');
	await expect(frame.locator('#out')).toHaveText('area = 12');

	const rejected = await showDemo({ title: 'Area', html: BROKEN_AREA });
	expect(rejected.text).toContain('area boom');
	await expect(page.getByTestId('demo-failed-check')).toContainText('area boom');
	await expect(frame.locator('#out')).toHaveText('area = 12');
	await shot(page, testInfo.outputPath('demos-failed-check.png'));
	const fixed = await showDemo({
		title: 'Area',
		before: "<script>console.error('area boom')</script>",
		after: ''
	});
	expect(fixed.error).toBe(false);
	await expect(page.getByTestId('demo-failed-check')).toHaveCount(0);
	await expect(frame.locator('#out')).toHaveText('area = 12');
	const missing = await showDemo({ title: 'Area', before: 'not in the demo', after: 'x' });
	expect(missing.error).toBe(true);
	expect(missing.text).toContain('is not in the demo');

	await page.getByTestId('demo-chooser').click();
	await expect(page.getByTestId('demo-choice')).toHaveText(['Area', 'Slope']);
});

test('code-demos-failure-signals', async ({
	page,
	request,
	dataDirectory,
	seedCodeDemos
}, testInfo) => {
	await useDemoBrowser(request);
	const { showDemo } = await startCodeSession({ page, dataDirectory, seedCodeDemos }, [
		{ title: 'Slope', html: SLOPE }
	]);
	await openDemos(page);
	const toggle = toggleOf(page);
	const chooser = page.getByTestId('demo-chooser');
	const refusals: [string, string, string][] = [
		['Eval', NEW_FUNCTION, 'unsafe-eval'],
		['Http', HTTP_SCRIPT, 'http://example.invalid/lib.js'],
		['Storage', LOCAL_STORAGE, 'localStorage']
	];

	const refusedFirst = await showDemo({ title: refusals[0][0], html: refusals[0][1] });
	expect(refusedFirst.text).toContain(refusals[0][2]);
	await expect(page.getByTestId('chooser-dot')).toBeVisible();
	await expect(chooser).toContainText('Slope');
	await shot(page, testInfo.outputPath('demos-chooser-dot.png'));
	await chooser.click();
	await expect(page.getByTestId('chooser-dot')).toHaveCount(0);
	await page.keyboard.press('Escape');

	await filesTab(page).click();
	const refusedSecond = await showDemo({ title: refusals[1][0], html: refusals[1][1] });
	expect(refusedSecond.text).toContain(refusals[1][2]);
	await expect(page.getByTestId('demos-dot')).toBeVisible();
	await expect(filesTab(page)).toHaveAttribute('aria-selected', 'true');

	// Seen in Demos, then closed: the next dots can only come from the next failure.
	await demosTab(page).click();
	await toggle.click();
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	await expect(page.getByTestId('panel-toggle-dot')).toHaveCount(0);
	await expect(page.getByTestId('header-demos-dot')).toHaveCount(0);
	const refusedThird = await showDemo({ title: refusals[2][0], html: refusals[2][1] });
	expect(refusedThird.text).toContain(refusals[2][2]);
	await expect(page.getByTestId('panel-toggle-dot')).toBeVisible();
	await expect(page.getByTestId('header-demos-dot')).toBeVisible();
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	await shot(page, testInfo.outputPath('demos-closed-dot.png'));
	await page.locator('[data-open-tab="demos"]').click();
	await expect(toggle).toHaveAttribute('aria-expanded', 'true');
	await expect(demosTab(page)).toHaveAttribute('aria-selected', 'true');
	await expect(page.getByTestId('demos-dot')).toHaveCount(0);
	await expect(page.getByTestId('panel-toggle-dot')).toHaveCount(0);
	await expect(page.getByTestId('chooser-dot')).toBeVisible();

	for (const [title, , needle] of refusals) {
		await chooser.click();
		await page.getByTestId('demo-choice').filter({ hasText: title }).click();
		await expect(page.getByTestId('demo-failed-check')).toContainText(needle);
	}
	await shot(page, testInfo.outputPath('demos-refused.png'));
});

test('code-demos-link', async ({
	page,
	request,
	browser,
	dataDirectory,
	seedCodeDemos
}, testInfo) => {
	await useDemoBrowser(request);
	const { sessionId, showDemo } = await startCodeSession({ page, dataDirectory, seedCodeDemos });
	const broken = resolve(dataDirectory, 'broken-browser.sh');
	await writeFile(broken, '#!/bin/sh\nexit 1\n');
	await chmod(broken, 0o755);
	await setDemoBrowser(request, broken);
	const offline = await showDemo({ title: 'Offline', html: SPY });
	expect(offline.error).toBe(false);
	expect(offline.text).toContain('not been run');
	const link = offline.text.match(/http:\/\/\S+\/demos\/[\w-]+/)![0];
	await openDemos(page);
	await expect(page.getByTestId('demo-unchecked')).toBeVisible();
	await shot(page, testInfo.outputPath('demos-unchecked.png'));

	const visitor = await browser.newContext();
	const linkPage = await visitor.newPage();
	await linkPage.clock.install();
	await linkPage.goto(link);
	await linkPage.clock.pauseAt(new Date(Date.now() + 1000));
	const shown = linkPage.frameLocator('iframe[sandbox]');
	await expect(shown.locator('#out')).toHaveText('saved without a check');
	await expect(linkPage.locator('iframe[sandbox]')).toHaveAttribute('sandbox', 'allow-scripts');
	const spy = JSON.parse((await shown.locator('#spy').textContent())!);
	const token = link.split('/').pop()!;
	expect(spy.href).toMatch(/^blob:/);
	expect(spy.base).toMatch(/^blob:/);
	expect(spy.referrer).toBe('');
	expect(spy.parent).toBe('blocked');
	expect(JSON.stringify(spy)).not.toContain(token);
	expect(await linkPage.content()).not.toContain(token);
	expect(await visitor.cookies()).toEqual([]);
	await shot(linkPage, testInfo.outputPath('demos-link.png'));
	const origin = new URL(link).origin;
	expect((await visitor.request.get(`${origin}/demos/not-a-link`)).status()).toBe(404);
	expect((await visitor.request.get(`${origin}/api/code/sessions`)).status()).toBe(403);

	// The page asks for the demo's status every 10 s; the test moves its clock instead of waiting.
	const poll = async () => {
		const answered = linkPage.waitForResponse((response) => response.url().endsWith('/status'));
		await linkPage.clock.runFor(10_000);
		await answered;
	};
	await linkPage.evaluate(() => Object.assign(window, { sameDocument: true }));
	await useDemoBrowser(request);
	await expect(page.getByTestId('demo-unchecked')).toHaveCount(0, { timeout: 20_000 });
	await expect(page.frameLocator('[data-testid="demo-iframe"]').locator('#out')).toHaveText(
		'saved without a check'
	);
	await shot(page, testInfo.outputPath('demos-checked-later.png'));
	await poll();
	await linkPage.waitForTimeout(250);
	expect(await linkPage.evaluate(() => 'sameDocument' in window)).toBe(true);
	await expect(shown.locator('#out')).toHaveText('saved without a check');

	const changed = await showDemo({
		title: 'Offline',
		before: 'saved without a check',
		after: 'saved after a change'
	});
	expect(changed.error).toBe(false);
	await poll();
	await expect(shown.locator('#out')).toHaveText('saved after a change');
	expect(await linkPage.evaluate(() => 'sameDocument' in window)).toBe(false);

	await page.goto('/');
	expect((await page.request.delete(`/api/sessions/${sessionId}`)).ok()).toBe(true);
	await linkPage.clock.runFor(10_000);
	await expect(linkPage.getByText('This demo was deleted.')).toBeVisible({ timeout: 15_000 });
	await expect(linkPage.locator('iframe')).toHaveCount(0);
	await shot(linkPage, testInfo.outputPath('demos-link-gone.png'));
	expect((await visitor.request.get(link)).status()).toBe(404);
	await visitor.close();
});

test('code-demos-new-demo-notice', async ({
	page,
	request,
	dataDirectory,
	seedCodeDemos
}, testInfo) => {
	await useDemoBrowser(request);
	const { sessionId, showDemo } = await startCodeSession({ page, dataDirectory, seedCodeDemos });
	const notice = page.getByTestId('side-panel-notice');
	const rowDot = page.getByTestId('session-demo-dot');
	const toggle = toggleOf(page);
	const leave = () => page.getByTestId('sidebar-graph').click();
	const comeBack = async () => {
		await page.locator(`a[href="/session/${sessionId}"]`).first().click();
		await expect(page.locator('[data-terminal-pane]').first()).toBeVisible();
	};

	// A demo that fails its check says nothing: no message, no mark on the row.
	const failed = await showDemo({ title: 'Area', html: BROKEN_AREA }, leave);
	expect(failed.text).toContain('area boom');
	await expect(page.getByTestId('side-panel-notices')).toBeAttached();
	await expect(notice).toHaveCount(0);
	await expect(rowDot).toHaveCount(0);
	await comeBack();

	// A demo that passes while another page is open: a message, and a mark that outlasts it.
	const passed = await showDemo({ title: 'Slope', html: SLOPE }, leave);
	expect(passed.error).toBe(false);
	await expect(notice).toContainText('New demo: Slope');
	await expect(rowDot).toBeVisible();
	await expect(page.getByTestId('side-panel-notices')).toHaveAttribute('aria-live', 'polite');
	await shot(page, testInfo.outputPath('demos-notice.png'));
	await expect(notice).toHaveCount(0, { timeout: 12_000 });
	await expect(rowDot).toBeVisible();

	// Opening the session shows the same mark on the panel; seeing Demos clears both.
	await comeBack();
	await expect(rowDot).toBeVisible();
	await expect(page.getByTestId('header-demos-dot')).toBeVisible();
	await page.locator('[data-open-tab="demos"]').click();
	await expect(demosTab(page)).toHaveAttribute('aria-selected', 'true');
	await expect(rowDot).toHaveCount(0);
	await toggle.click();
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');

	// Open lands on the demo the message named, with the closed panel opened on Demos.
	const second = await showDemo({ title: 'Area', html: AREA }, leave);
	expect(second.error).toBe(false);
	await expect(notice).toContainText('New demo: Area');
	await notice.getByRole('button', { name: 'Open', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/session/${sessionId}$`));
	await expect(toggle).toHaveAttribute('aria-expanded', 'true');
	await expect(demosTab(page)).toHaveAttribute('aria-selected', 'true');
	await expect(page.getByTestId('demo-chooser')).toContainText('Area');
	await expect(page.frameLocator('[data-testid="demo-iframe"]').locator('#out')).toHaveText(
		'area = 12'
	);
	await expect(notice).toHaveCount(0);
	await expect(rowDot).toHaveCount(0);
	await shot(page, testInfo.outputPath('demos-notice-opened.png'));
});
