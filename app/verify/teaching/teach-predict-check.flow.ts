import { test, expect } from '../fixtures';
import { startLesson, selectOption } from '../questions';
import { planPanel, sendLessonMessage, waitForPlan } from '../teaching';

test.use({ script: 'verify/scripts/teach-predict-check.json' });

test('teach-predict-check', async ({ page }, testInfo) => {
	await startLesson(page);
	await waitForPlan(page);
	const panel = planPanel(page);
	await expect(panel.getByTestId('plan-node-slope')).toHaveAttribute('data-status', 'upcoming');
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	await expect(panel).toBeHidden();
	await page.getByTestId('plan-block').click();
	await waitForPlan(page);

	await sendLessonMessage(page, 'Let’s start.');
	const dock = page.getByTestId('question-dock');
	await expect(dock.getByText('Prediction', { exact: true })).toBeVisible();
	await expect(page.getByTestId('teach-check-reveal')).toBeHidden();
	await expect(page.getByTestId('phase-chip')).toHaveText('Teaching');
	await expect(page.getByTestId('phase-divider-teach')).toHaveCount(1);
	await expect(panel.getByTestId('plan-node-slope')).toHaveAttribute('data-status', 'current');
	await expect(panel.getByTestId('plan-current-glow')).toBeVisible();

	const view = panel.getByTestId('plan-view');
	const initial = Number(await view.getAttribute('data-zoom'));
	await panel.getByRole('button', { name: 'Zoom in' }).click();
	await expect
		.poll(async () => Number(await view.getAttribute('data-zoom')))
		.toBeGreaterThan(initial);
	const viewport = panel.getByRole('region', { name: /Plan viewport/ });
	const box = (await viewport.boundingBox())!;
	const beforeDrag = await view.getAttribute('style');
	await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
	await page.mouse.down();
	await page.mouse.move(box.x + box.width / 2 + 35, box.y + box.height / 2 + 15);
	await page.mouse.up();
	await expect(view).not.toHaveAttribute('style', beforeDrag!);
	await panel.getByRole('button', { name: 'Fit plan to screen' }).click();
	await expect.poll(async () => Number(await view.getAttribute('data-zoom'))).toBe(initial);
	await panel.getByRole('button', { name: 'Zoom in' }).click();
	await panel.getByRole('button', { name: 'Zoom out' }).click();
	await expect.poll(async () => Number(await view.getAttribute('data-zoom'))).toBeCloseTo(initial);

	await selectOption(page, 'The steeper line');
	await page.getByRole('button', { name: 'Submit answer' }).click();
	const reveal = page.getByTestId('teach-check-reveal');
	await expect(reveal).toBeVisible();
	await expect(dock).toBeHidden();
	await expect(panel.getByTestId('plan-node-slope')).toHaveAttribute('data-status', 'visited');
	await expect(panel.getByTestId('plan-node-secant')).toHaveAttribute('data-status', 'current');
	await page.reload();
	await expect(reveal).toBeVisible();
	await expect(dock).toBeHidden();
	const reading = page.getByRole('textbox', { name: 'Thinking while reading' });
	await reading.fill('Two points give me an average.');
	await reading.press('Enter');
	await expect(dock.getByText('Check', { exact: true })).toBeVisible();
	await expect(page.getByRole('textbox', { name: 'Your thinking' })).toHaveCSS(
		'min-height',
		'72px'
	);
	await selectOption(page, 'Average rate of change');
	await page.getByRole('button', { name: 'Submit answer' }).click();
	await expect(page.getByTestId('reading-thinking-block')).toContainText(
		'Two points give me an average.'
	);
	await expect(page.getByTestId('phase-divider-teach')).toHaveCount(1);
	await expect(page.getByText('Exactly. That average rate is the secant slope.')).toBeVisible();
	await page.getByTestId('plan-block').click();
	await expect(panel.getByTestId('plan-node-secant')).toHaveAttribute('data-status', 'current');

	const passage = page
		.locator('[data-prose-part]')
		.filter({ hasText: 'A secant joins two points.' });
	const scrollTranscriptToTop = () =>
		passage.evaluate((element) => {
			for (let node = element.parentElement; node; node = node.parentElement)
				if (node.scrollHeight > node.clientHeight) node.scrollTop = 0;
		});
	await expect(panel.getByRole('button', { name: /Name the derivative/ })).toHaveCount(0);
	await scrollTranscriptToTop();
	await panel.getByRole('button', { name: 'Read a secant: Go to teaching step' }).click();
	await expect(passage).toBeInViewport();
	await expect(passage).toHaveAttribute('data-jump-highlight', '');
	await page.screenshot({ path: testInfo.outputPath('plan-jump.png') });

	await panel.getByRole('button', { name: 'Expand plan' }).click();
	const expanded = page.getByTestId('plan-expanded');
	await expect(expanded.getByTestId('plan-node-secant')).toBeVisible();
	const fullWindow = { x: 0, y: 0, ...page.viewportSize() };
	expect(await expanded.boundingBox()).toEqual(fullWindow);
	expect(await expanded.getByTestId('plan-viewport').boundingBox()).toEqual(fullWindow);
	await page.screenshot({
		path: testInfo.outputPath('plan-expanded.png'),
		animations: 'disabled'
	});
	await scrollTranscriptToTop();
	await expanded
		.getByRole('button', { name: 'Compare slopes: Go to teaching step' })
		.press('Enter');
	await expect(expanded).toBeHidden();
	await expect(passage).toBeInViewport();

	const mermaid = page.getByTestId('md-mermaid');
	await mermaid.getByRole('button', { name: 'Expand diagram' }).click();
	const zoomedMermaid = page.getByTestId('md-mermaid-zoomed');
	await expect(zoomedMermaid).toBeVisible();
	expect(await zoomedMermaid.boundingBox()).toEqual(fullWindow);
	await page.screenshot({
		path: testInfo.outputPath('mermaid-expanded.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Close zoomed view' }).click();
	await expect(zoomedMermaid).toBeHidden();
});
