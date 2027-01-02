import { test, expect } from '../fixtures';
import { seedTeaching, useDemoBrowser } from '../jobs';
import { filler } from '../compaction';
import { sendLessonMessage } from '../teaching';
import script from '../scripts/job-demo.json' with { type: 'json' };

test.use({ script: 'verify/scripts/job-demo.json' });

// The demo agent runs, its demo passes a real Chromium check, and its view choice survives a reload.
test('job-demo', async ({ page, request, appendEntries }) => {
	await useDemoBrowser(request);
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await page.goto(`/session/${id}`);
	await sendLessonMessage(page, 'Explain secant slopes');
	await expect(page.getByTestId('dispatch-card')).toContainText('Demo agent');
	const card = page.getByTestId('demo-card');
	await expect(card).toBeVisible({ timeout: 30_000 });
	await expect(page.getByText('The demo is ready', { exact: false })).toBeVisible();
	// The new demo only dots the Demos tab: no panel, no message, no sidebar dot.
	await expect(page.getByTestId('panel-toggle-dot')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await expect(page.getByTestId('side-panel-notice')).toHaveCount(0);
	await expect(page.getByTestId('session-demo-dot')).toHaveCount(0);
	const iframe = card.getByTestId('demo-iframe');
	await expect(iframe).toHaveAttribute('sandbox', 'allow-scripts');
	const demo = page.frameLocator('[data-testid="demo-iframe"]');
	await expect(demo.locator('#out')).toHaveText('slope = 4.00');
	await expect.poll(async () => (await iframe.boundingBox())?.height).toBeGreaterThan(200);
	await demo.locator('#x').fill('2');
	await expect(demo.locator('#out')).toHaveText('slope = 3.00');

	const invert = card.getByRole('switch', { name: 'Invert demo brightness' });
	await expect(invert).not.toBeChecked();
	const savedView = page.waitForResponse(
		(response) =>
			response.request().method() === 'PUT' && response.url().includes('/artifact-views/')
	);
	await invert.click();
	const saved = await savedView;
	expect(saved.ok()).toBe(true);
	await saved.finished();
	await expect(iframe).toHaveCSS('filter', /invert/);
	const { jobs } = await (await request.get(`/api/jobs?session=${id}`)).json();
	await expect
		.poll(async () => (await (await request.get(`/api/sessions/${id}`)).json()).artifact_views)
		.toEqual({ [`steer_${id}_${jobs[0].id}`]: true });
	await page.reload();
	const reloaded = page.getByTestId('demo-card');
	await expect(reloaded.getByRole('switch', { name: 'Invert demo brightness' })).toBeChecked();
	await expect(reloaded.getByTestId('demo-iframe')).toHaveCSS('filter', /invert/);
});

// The card is seeded, so this test needs no agent run and no Chromium check.
test('job-demo zoom', async ({ page, request, appendEntries }, testInfo) => {
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await appendEntries(id, [
		{
			kind: 'marker',
			entry_id: 'steer_demo',
			marker_type: 'subagent-steer',
			content: 'Secant slope demo',
			display: true,
			details: { kind: 'demo', result: { title: 'Secant slope', html: scriptedDemo() } }
		}
	]);
	await page.goto(`/session/${id}`);
	const card = page.getByTestId('demo-card');
	await expect(card).toBeVisible();
	const demo = page.frameLocator('[data-testid="demo-iframe"]');
	await expect(demo.locator('#out')).toHaveText('slope = 4.00');
	await demo.locator('#x').fill('2');
	await expect(demo.locator('#out')).toHaveText('slope = 3.00');

	await card.scrollIntoViewIfNeeded();
	const heightBefore = (await card.boundingBox())!.height;
	await card.getByTestId('demo-zoom').click();
	await expect(page.getByTestId('demo-spacer')).toBeVisible();
	expect((await page.getByTestId('demo-spacer').boundingBox())!.height).toBeCloseTo(
		heightBefore,
		0
	);
	await expect(demo.locator('#out')).toHaveText('slope = 3.00');
	await expect.poll(async () => (await card.boundingBox())!.width).toBeGreaterThan(800);
	await page.screenshot({ path: testInfo.outputPath('demo-zoomed.png'), animations: 'disabled' });
	await demo.locator('#x').fill('3');
	await demo.locator('#x').focus();
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('demo-spacer')).toHaveCount(0);
	await expect(demo.locator('#out')).toHaveText('slope = 4.00');
	await card.getByTestId('demo-zoom').click();
	await expect(demo.locator('#out')).toHaveText('slope = 4.00');
	await page.keyboard.press('Escape');
	await card.getByTestId('demo-zoom').click();
	await page.mouse.click(5, 5);
	await expect(page.getByTestId('demo-spacer')).toHaveCount(0);
	await card.getByTestId('demo-zoom').click();
	await card.getByTestId('demo-zoom').click();
	await expect(page.getByTestId('demo-spacer')).toHaveCount(0);
	await demo.locator('#x').fill('2');
	await expect(demo.locator('#out')).toHaveText('slope = 3.00');
});

// The cards are seeded, so this test needs no agent run and no Chromium check.
test('job-demo tab', async ({ page, request, appendEntries }, testInfo) => {
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	const demoMarker = (entry_id: string, title: string) => ({
		kind: 'marker' as const,
		entry_id,
		marker_type: 'subagent-steer' as const,
		content: title,
		display: true,
		details: { kind: 'demo', result: { title, html: scriptedDemo() } }
	});
	await appendEntries(id, [
		demoMarker('steer_one', 'Secant slope'),
		demoMarker('steer_two', 'Tangent')
	]);
	await page.goto(`/session/${id}`);
	await expect(page.getByTestId('demo-card')).toHaveCount(2);
	await expect(page.getByTestId('panel-toggle-dot')).toHaveCount(0);

	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await panel.getByRole('tab', { name: 'Demos', exact: true }).click();
	const tab = panel.getByTestId('lesson-demos-panel');
	await expect(tab.getByTestId('demo-chooser')).toContainText('Tangent');
	// One live copy: the demo on show is docked in the tab and its card is a compact row.
	const inTab = tab.frameLocator('[data-testid="demo-iframe"]');
	await expect(inTab.locator('#out')).toHaveText('slope = 4.00');
	await inTab.locator('#x').fill('2');
	await expect(inTab.locator('#out')).toHaveText('slope = 3.00');
	await expect(page.getByTestId('demo-docked-row')).toHaveCount(1);
	await expect(page.getByTestId('demo-iframe')).toHaveCount(2);
	await page.screenshot({ path: testInfo.outputPath('demos-tab.png'), animations: 'disabled' });

	await tab.getByTestId('demo-chooser').click();
	await page.getByTestId('demo-choice').last().click();
	await expect(tab.getByTestId('demo-chooser')).toContainText('Secant slope');
	await panel.getByRole('tab', { name: 'Plan', exact: true }).click();
	await expect(tab.getByTestId('demo-iframe')).toHaveCount(0);
	await expect(page.getByTestId('demo-card')).toHaveCount(2);
});

// Written, not run by the author. Move to panel keeps the one live frame and its state, and Move back returns it.
test('job-demo dock', async ({ page, request, appendEntries }, testInfo) => {
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await appendEntries(id, [seededDemo('steer_one', 'Secant slope')]);
	await page.goto(`/session/${id}`);
	const card = page.getByTestId('demo-card');
	const inCard = card.frameLocator('[data-testid="demo-iframe"]');
	await expect(inCard.locator('#out')).toHaveText('slope = 4.00');
	await inCard.locator('#x').fill('2');
	await expect(inCard.locator('#out')).toHaveText('slope = 3.00');

	await card.getByRole('button', { name: 'Move to panel' }).click();
	const tab = page
		.getByRole('complementary', { name: 'Session tools' })
		.getByTestId('lesson-demos-panel');
	await expect(tab.getByTestId('demo-iframe')).toHaveCount(1);
	await expect(page.getByTestId('demo-iframe')).toHaveCount(1);
	await expect(tab.frameLocator('[data-testid="demo-iframe"]').locator('#out')).toHaveText(
		'slope = 3.00'
	);
	await expect(card.getByTestId('demo-docked-row')).toContainText('In the Demos panel');
	await page.screenshot({ path: testInfo.outputPath('demo-docked.png'), animations: 'disabled' });

	await tab.getByRole('button', { name: 'Move back to conversation' }).click();
	await expect(card.getByTestId('demo-iframe')).toHaveCount(1);
	await expect(page.getByTestId('demo-iframe')).toHaveCount(1);
	await expect(card.frameLocator('[data-testid="demo-iframe"]').locator('#out')).toHaveText(
		'slope = 3.00'
	);
	await page.screenshot({ path: testInfo.outputPath('demo-returned.png'), animations: 'disabled' });
});

// Written, not run by the author. With the Side panel setting every demo is a compact row and an old lesson opens nothing.
test('job-demo side panel setting', async ({ page, request, appendEntries }, testInfo) => {
	await page.addInitScript(() => localStorage.setItem('verstehen-lesson-demos-in', 'panel'));
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await appendEntries(id, [
		seededDemo('steer_one', 'Secant slope'),
		seededDemo('steer_two', 'Tangent')
	]);
	await page.goto(`/session/${id}`);
	await expect(page.getByTestId('demo-docked-row')).toHaveCount(2);
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const panel = page.getByRole('complementary', { name: 'Session tools' });
	await panel.getByRole('tab', { name: 'Demos', exact: true }).click();
	await expect(page.getByTestId('demo-iframe')).toHaveCount(1);
	await page.getByRole('button', { name: 'Move back' }).first().click();
	await expect(page.getByTestId('demo-docked-row')).toHaveCount(1);
	await page.screenshot({
		path: testInfo.outputPath('demo-side-panel.png'),
		animations: 'disabled'
	});
});

function seededDemo(entry_id: string, title: string) {
	return {
		kind: 'marker' as const,
		entry_id,
		marker_type: 'subagent-steer' as const,
		content: title,
		display: true,
		details: { kind: 'demo', result: { title, html: scriptedDemo() } }
	};
}

function scriptedDemo() {
	for (const step of script) {
		if (!('tool_calls' in step)) continue;
		for (const call of step.tool_calls ?? []) {
			if (call.name === 'write_demo' && 'html' in call.arguments) return call.arguments.html;
		}
	}
	throw new Error('Add a write_demo call to the job-demo script.');
}

test('demo frames follow the viewport and stay live while zoomed', async ({
	page,
	request,
	appendEntries
}) => {
	// A demo far from the viewport is not loaded; it loads when near and unloads when far again.
	const id = await seedTeaching(request, appendEntries, 'Secant slopes');
	await appendEntries(id, [
		{
			kind: 'marker',
			entry_id: 'steer_demo',
			marker_type: 'subagent-steer',
			content: 'Secant slope demo',
			display: true,
			details: { kind: 'demo', result: { title: 'Secant slope', html: scriptedDemo() } }
		},
		...filler(30, 600)
	]);
	await page.goto(`/session/${id}`);
	const farCard = page.getByTestId('demo-card');
	const iframe = farCard.getByTestId('demo-iframe');
	const demo = page.frameLocator('[data-testid="demo-iframe"]');
	const viewport = page.locator('[data-slot="message-scroller-viewport"]');
	const box = (await viewport.boundingBox())!;
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
	// Newest rows render first; a reader scrolling up while older rows render keeps their place.
	const newest = page.getByText('Tutor turn 30');
	await expect(newest).toBeVisible();
	await page.mouse.wheel(0, -200);
	const readTop = async () => (await newest.boundingBox())!.y;
	let readingAt = await readTop();
	await expect
		.poll(async () => readingAt === (readingAt = await readTop()), { intervals: [100] })
		.toBe(true);
	const load = page.getByRole('button', { name: 'Load previous messages' });
	await expect(load).toBeAttached();
	expect(await readTop()).toBeCloseTo(readingAt, 0);
	// The demo is older than the newest rows, so it is loaded first.
	await load.press('Enter');
	await expect(farCard).toBeAttached();
	const scrollTo = async (where: 'start' | 'end') => {
		await expect
			.poll(
				() =>
					viewport.evaluate(async (element, where) => {
						element.scrollTo(0, where === 'end' ? element.scrollHeight : 0);
						await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
						return element.scrollTop < 1
							? 'start'
							: element.scrollTop + element.clientHeight > element.scrollHeight - 1
								? 'end'
								: 'middle';
					}, where),
				{ intervals: [50] }
			)
			.toBe(where);
	};
	await scrollTo('end');
	await expect(page.getByText('Tutor turn 30')).toBeVisible();
	await expect(page.getByTestId('demo-iframe')).toHaveCount(0);
	// Paint every content-visibility: auto row once so scrollHeight only reflects demo unload/reload.
	await viewport.evaluate(
		(element) =>
			new Promise<void>((done) => {
				const step = Math.max(200, Math.floor(element.clientHeight * 0.75));
				const advance = () => {
					if (element.scrollTop <= 0) return done();
					element.scrollTop = Math.max(0, element.scrollTop - step);
					requestAnimationFrame(() => requestAnimationFrame(advance));
				};
				requestAnimationFrame(() => requestAnimationFrame(advance));
			})
	);
	await expect(page.getByTestId('demo-iframe')).toHaveCount(1);
	await expect(demo.locator('#out')).toHaveText('slope = 4.00');
	await expect.poll(async () => (await iframe.boundingBox())?.height).toBeGreaterThan(200);
	const loadedHeight = await iframe.evaluate((element) => element.style.height);
	const placeholder = page.getByTestId('demo-placeholder');
	const scrollHeight = () => viewport.evaluate((element) => element.scrollHeight);
	const unloadedScrollHeights: number[] = [];
	for (let round = 0; round < 2; round++) {
		await scrollTo('end');
		await expect(page.getByTestId('demo-iframe')).toHaveCount(0);
		await expect(placeholder).toHaveCount(1);
		expect(await placeholder.evaluate((element) => element.style.height)).toBe(loadedHeight);
		unloadedScrollHeights.push(await scrollHeight());
		await scrollTo('start');
		await expect(page.getByTestId('demo-iframe')).toHaveCount(1);
	}
	expect(unloadedScrollHeights[1]).toBe(unloadedScrollHeights[0]);

	// An error belongs to the loaded frame: scrolled away and back, the banner is gone until it errors again.
	const errorChip = page.getByTestId('demo-error-chip');
	const throwInDemo = async () => {
		const frame = await (await iframe.elementHandle())!.contentFrame();
		await frame!.evaluate(() =>
			parent.postMessage({ type: 'demo-error', message: 'flow boom' }, '*')
		);
	};
	await throwInDemo();
	await expect(errorChip).toContainText('flow boom');
	const scrollHeightWithError = await scrollHeight();
	await scrollTo('end');
	await expect(page.getByTestId('demo-iframe')).toHaveCount(0);
	await expect(errorChip).toHaveCount(0);
	expect(await scrollHeight()).toBe(scrollHeightWithError);
	await scrollTo('start');
	await expect(page.getByTestId('demo-iframe')).toHaveCount(1);
	await expect(demo.locator('#out')).toHaveText('slope = 4.00');
	await expect(errorChip).toHaveCount(0);
	await throwInDemo();
	await expect(errorChip).toContainText('flow boom');

	// A zoomed demo is never unloaded, even scrolled far away; it unloads once zoom closes.
	await demo.locator('#x').fill('2');
	await farCard.getByTestId('demo-zoom').click();
	await viewport.evaluate((element) => element.scrollTo(0, element.scrollHeight));
	await expect(page.getByText('Tutor turn 30')).toBeInViewport();
	await page.evaluate(
		() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
	);
	await expect(demo.locator('#out')).toHaveText('slope = 3.00');
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('demo-iframe')).toHaveCount(0);
});
