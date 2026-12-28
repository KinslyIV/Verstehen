import { test, expect } from '../fixtures';
import { expectSubmitInsideDock, startLesson } from '../questions';

test.use({
	script: 'verify/scripts/question-columns.json',
	viewport: { width: 360, height: 780 },
	isMobile: true,
	hasTouch: true
});

test('question-layout-phone', async ({ page }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toHaveAttribute('data-question-layout', 'stacked');
	const option = dock.getByRole('radio', { name: /arbitrarily worse/ });
	await option.tap();
	await expect(option).toHaveAttribute('aria-checked', 'true');
	const thinking = 'A late stop can be much farther away.';
	await dock.getByRole('textbox', { name: 'Your thinking' }).fill(thinking);
	await expectSubmitInsideDock(dock);
	const attachBox = (await dock.getByTestId('dock-attach').boundingBox())!;
	const submitBox = (await dock.getByRole('button', { name: 'Submit answer' }).boundingBox())!;
	expect(Math.abs(attachBox.y - submitBox.y)).toBeLessThanOrEqual(4);
	await page.screenshot({ path: test.info().outputPath('phone-dock.png'), animations: 'disabled' });

	// Simulated soft keyboard (360x420) keeps the submit arrow visible without manual scrolling.
	await page.setViewportSize({ width: 360, height: 420 });
	const frame = page.locator('[data-dock-viewport]');
	const submit = dock.getByRole('button', { name: 'Submit answer' });
	await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).overflowY)).toBe('auto');
	await expect
		.poll(async () => {
			const [frameBox, btnBox] = await Promise.all([frame.boundingBox(), submit.boundingBox()]);
			return (
				!!frameBox &&
				!!btnBox &&
				btnBox.y >= frameBox.y - 1 &&
				btnBox.y + btnBox.height <= Math.min(frameBox.y + frameBox.height, 420) + 1
			);
		})
		.toBe(true);
	await page.screenshot({
		path: test.info().outputPath('phone-short-keyboard.png'),
		animations: 'disabled'
	});
	// A real wheel: the dock holds its position after a switch until the learner scrolls.
	await frame.hover({ position: { x: 20, y: 10 } });
	await page.mouse.wheel(0, -10_000);
	await expect(dock.getByText(/A delivery company/i)).toBeInViewport();
	await page.setViewportSize({ width: 360, height: 780 });

	await dock.getByRole('button', { name: 'Collapse question' }).tap();
	await expect(dock).toBeHidden();
	const bar = page.getByTestId('question-dock-bar');
	await expect(bar).toBeVisible();
	await expect(
		page.getByRole('region', { name: 'Conversation' }).getByText('Teach me about derivatives')
	).toBeInViewport();
	await page.screenshot({
		path: test.info().outputPath('phone-collapsed.png'),
		animations: 'disabled'
	});
	await bar.tap();
	await expect(dock).toBeVisible();
	await expect(option).toHaveAttribute('aria-checked', 'true');
	await expect(dock.getByRole('textbox', { name: 'Your thinking' })).toHaveText(thinking);
	await submit.tap();
	const answered = page.getByTestId('answered-card');
	await expect(answered).toHaveAttribute('data-question-layout', 'stacked');
	await expect(answered).toContainText(thinking);
	await expect(answered.getByTestId('answered-confidence')).toBeVisible();
	const tag = answered.getByTestId('answered-option-tag').first();
	await expect(tag).toBeVisible();

	for (const width of [320, 360, 390]) {
		await page.setViewportSize({ width, height: 780 });
		await tag.evaluate((el) => el.scrollIntoView({ block: 'center' }));
		const metrics = await tag.evaluate((el) => {
			const label = el.previousElementSibling as HTMLElement;
			const lRect = label.getBoundingClientRect();
			const tRect = el.getBoundingClientRect();
			return {
				labelWidth: lRect.width,
				stacked: tRect.top >= lRect.bottom - 1,
				overflow: document.documentElement.scrollWidth - window.innerWidth
			};
		});
		expect(metrics.labelWidth).toBeGreaterThan(170);
		expect(metrics.stacked).toBe(true);
		expect(metrics.overflow).toBeLessThanOrEqual(0);
		if (width === 320 || width === 360) {
			await page.screenshot({
				path: test.info().outputPath(width === 320 ? 'phone-answer-320.png' : 'phone-answer.png'),
				animations: 'disabled'
			});
		}
	}
});
