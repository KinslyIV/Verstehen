import { chmod, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { useDemoBrowser } from '../jobs';
import { expectPrompt } from '../terminal';

test.use({
	script: 'verify/scripts/health.json',
	fakeAgents: true,
	fakeFolderPicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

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

test('code-demos', async ({ page, request, browser, dataDirectory }, testInfo) => {
	test.setTimeout(150_000);
	await useDemoBrowser(request);
	const workspace = resolve(dataDirectory, 'workspace');
	await mkdir(workspace);
	const created = await page.request.post('/api/code/sessions', { data: { folder: workspace } });
	expect(created.status()).toBe(200);
	const sessionId: string = (await created.json()).id;

	await page.goto(`/session/${sessionId}`);
	await expectPrompt(page.locator('[data-terminal-pane]').first(), 'workspace');
	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-claude').click();
	const agent = page.locator('[data-terminal-pane]').first();
	await expect(agent).toContainText('hook called');

	const answerFile = resolve(workspace, '.fake-demo-answer.json');
	let calls = 0;
	async function showDemo(args: Record<string, string>) {
		await rm(answerFile, { force: true });
		const file = resolve(dataDirectory, `demo-${calls++}.json`);
		await writeFile(file, JSON.stringify(args));
		await agent.click();
		await page.keyboard.type(`demo ${file}`);
		await page.keyboard.press('Enter');
		// The reply waits for a real Chromium check, which takes seconds on a cold start.
		await expect
			.poll(() => readFile(answerFile, 'utf8').catch(() => ''), { timeout: 30_000 })
			.not.toBe('');
		const answer = JSON.parse(await readFile(answerFile, 'utf8'));
		return { error: answer.isError as boolean, text: answer.content[0].text as string };
	}

	const toggle = page.getByRole('button', { name: 'Toggle right panel' });
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	const first = await showDemo({ title: 'Slope', html: SLOPE });
	expect(first.error).toBe(false);
	expect(first.text).toContain('passed');
	await expect(toggle).toHaveAttribute('aria-expanded', 'true');
	const panel = page.getByRole('complementary');
	await expect(panel.getByRole('tab', { name: 'Demos', exact: true })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	expect(
		await page.evaluate(() => document.activeElement?.closest('[data-terminal-pane]') !== null)
	).toBe(true);
	const frame = page.frameLocator('[data-testid="demo-iframe"]');
	await expect(page.getByTestId('demo-iframe')).toHaveAttribute('sandbox', 'allow-scripts');
	await expect(frame.locator('#out')).toHaveText('slope = 4.00');
	await frame.locator('#x').fill('3');
	await expect(frame.locator('#out')).toHaveText('slope = 6.00');
	await page.screenshot({ path: testInfo.outputPath('demos-opened.png'), animations: 'disabled' });

	await panel.getByRole('tab', { name: 'Files', exact: true }).click();
	await expect(page.getByTestId('demos-dot')).toHaveCount(0);
	const second = await showDemo({ title: 'Area', html: AREA });
	expect(second.error).toBe(false);
	await expect(page.getByTestId('demos-dot')).toBeVisible();
	await expect(panel.getByRole('tab', { name: 'Files', exact: true })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	expect(
		await page.evaluate(() => document.activeElement?.closest('[data-terminal-pane]') !== null)
	).toBe(true);
	await page.screenshot({ path: testInfo.outputPath('demos-dot.png'), animations: 'disabled' });
	await panel.getByRole('tab', { name: 'Demos', exact: true }).click();
	await expect(page.getByTestId('demos-dot')).toHaveCount(0);
	await expect(page.getByTestId('demo-chooser')).toContainText('Area');
	await expect(frame.locator('#out')).toHaveText('area = 12');

	const rejected = await showDemo({ title: 'Area', html: BROKEN_AREA });
	expect(rejected.text).toContain('area boom');
	await expect(page.getByTestId('demo-failed-check')).toContainText('area boom');
	await expect(frame.locator('#out')).toHaveText('area = 12');
	await page.screenshot({
		path: testInfo.outputPath('demos-failed-check.png'),
		animations: 'disabled'
	});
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
	await page.keyboard.press('Escape');

	const broken = resolve(dataDirectory, 'broken-browser.sh');
	await writeFile(broken, '#!/bin/sh\nexit 1\n');
	await chmod(broken, 0o755);
	await setDemoBrowser(request, broken);
	const offline = await showDemo({ title: 'Offline', html: SPY });
	expect(offline.error).toBe(false);
	expect(offline.text).toContain('not been run');
	const link = offline.text.match(/http:\/\/\S+\/demos\/[\w-]+/)![0];
	await page.getByTestId('demo-chooser').click();
	await page.getByTestId('demo-choice').filter({ hasText: 'Offline' }).click();
	await expect(page.getByTestId('demo-unchecked')).toBeVisible();
	await page.screenshot({
		path: testInfo.outputPath('demos-unchecked.png'),
		animations: 'disabled'
	});

	const visitor = await browser.newContext();
	const linkPage = await visitor.newPage();
	await linkPage.goto(link);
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
	await linkPage.screenshot({
		path: testInfo.outputPath('demos-link.png'),
		animations: 'disabled'
	});
	const origin = new URL(link).origin;
	expect((await visitor.request.get(`${origin}/demos/not-a-link`)).status()).toBe(404);
	expect((await visitor.request.get(`${origin}/api/code/sessions`)).status()).toBe(403);

	const reloaded = linkPage.waitForEvent('load', { timeout: 40_000 });
	await useDemoBrowser(request);
	await expect(page.getByTestId('demo-unchecked')).toHaveCount(0, { timeout: 30_000 });
	await reloaded;
	await expect(shown.locator('#out')).toHaveText('saved without a check');
	await expect(frame.locator('#out')).toHaveText('saved without a check');
	await page.screenshot({
		path: testInfo.outputPath('demos-checked-later.png'),
		animations: 'disabled'
	});

	const chooser = page.getByTestId('demo-chooser');
	const refusals: [string, string, string][] = [
		['Eval', NEW_FUNCTION, 'unsafe-eval'],
		['Http', HTTP_SCRIPT, 'http://example.invalid/lib.js'],
		['Storage', LOCAL_STORAGE, 'localStorage']
	];
	const [firstRefusal, ...otherRefusals] = refusals;
	const refusedFirst = await showDemo({ title: firstRefusal[0], html: firstRefusal[1] });
	expect(refusedFirst.text).toContain(firstRefusal[2]);
	await expect(page.getByTestId('chooser-dot')).toBeVisible();
	await expect(chooser).toContainText('Offline');
	await page.screenshot({
		path: testInfo.outputPath('demos-chooser-dot.png'),
		animations: 'disabled'
	});
	await chooser.click();
	await expect(page.getByTestId('chooser-dot')).toHaveCount(0);
	await page.keyboard.press('Escape');

	await panel.getByRole('tab', { name: 'Files', exact: true }).click();
	const refusedSecond = await showDemo({ title: otherRefusals[0][0], html: otherRefusals[0][1] });
	expect(refusedSecond.text).toContain(otherRefusals[0][2]);
	await expect(page.getByTestId('demos-dot')).toBeVisible();
	await expect(panel.getByRole('tab', { name: 'Files', exact: true })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await toggle.click();
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	const refusedThird = await showDemo({ title: otherRefusals[1][0], html: otherRefusals[1][1] });
	expect(refusedThird.text).toContain(otherRefusals[1][2]);
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	await toggle.click();
	await panel.getByRole('tab', { name: 'Demos', exact: true }).click();
	for (const [title, , needle] of refusals) {
		await chooser.click();
		await page.getByTestId('demo-choice').filter({ hasText: title }).click();
		await expect(page.getByTestId('demo-failed-check')).toContainText(needle);
	}
	await page.screenshot({
		path: testInfo.outputPath('demos-refused.png'),
		animations: 'disabled'
	});

	await page.goto('/');
	expect((await page.request.delete(`/api/sessions/${sessionId}`)).ok()).toBe(true);
	await expect(linkPage.getByText('This demo was deleted.')).toBeVisible({ timeout: 30_000 });
	await expect(linkPage.locator('iframe[sandbox]')).toBeHidden();
	await linkPage.screenshot({
		path: testInfo.outputPath('demos-link-gone.png'),
		animations: 'disabled'
	});
	expect((await visitor.request.get(link)).status()).toBe(404);
	await visitor.close();
});
