import { test, expect } from '../fixtures';

test.use({
	script: new URL('../scripts/practice-v2.json', import.meta.url).pathname
});

test('practice-v2', async ({ page }) => {
	await page.goto('/session/new?mode=practice');
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill('Practice calculus rules');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/(?!new)[^/]+$/);

	const dock = page.getByTestId('practice-dock');
	const field = dock.getByRole('textbox', { name: 'Your thinking' });
	await expect(dock).toContainText('sin');

	// Wrap up is disabled while a problem is active.
	const strip = page.getByTestId('practice-progress-strip');
	await expect(strip).toBeVisible();
	await expect(page.getByTestId('practice-wrap-up')).toBeDisabled();

	// Hint preserves the learner's text draft.
	await field.fill('Outer derivative is cos(x^2)');
	await page.getByTestId('practice-action-hint').click();
	await expect(page.getByTestId('thinking-action-label').first()).toHaveText('Hint request');
	await expect(page.getByText(/inner function/)).toBeVisible();
	await expect(field).toHaveText('Outer derivative is cos(x^2)');

	// Ask sends clarifying question and clears draft.
	await field.fill('With respect to x?');
	await page.getByTestId('practice-action-ask').click();
	await expect(page.getByText('Clarifying question')).toBeVisible();
	await expect(page.getByText(/with respect to/)).toBeVisible();
	await expect(field).toHaveText('');

	await page.screenshot({
		path: test.info().outputPath('dock-actions.png'),
		animations: 'disabled'
	});

	// More menu -> Easier voids problem and immediately poses replacement.
	await page.getByTestId('practice-action-more').click();
	await page.getByTestId('practice-action-step-down').click();
	await expect(page.getByText('Problem replaced.')).toBeVisible();
	await expect(dock).toContainText('x^3');

	// Solve the replacement problem cleanly.
	await field.fill('3x^2');
	await dock.getByRole('button', { name: 'Submit thinking' }).click();
	await expect(page.getByTestId('conclude-outcome')).toHaveText('Solved');
	await expect(strip).toContainText('1 solved');

	// Next problem -> Show solution queues a retest.
	await page.getByTestId('next-problem').click();
	await expect(dock).toContainText('e^x');
	await page.getByTestId('practice-action-more').click();
	await page.getByTestId('practice-action-show-solution').click();
	await expect(page.getByTestId('conclude-outcome').last()).toHaveText('Surrendered');
	await expect(strip).toContainText('1 retest pending');

	// Expand progress strip to inspect pending retest queue.
	await page.getByTestId('practice-progress-toggle').click();
	await expect(page.getByTestId('practice-retest-queue')).toContainText('Product rule');
	await page.screenshot({
		path: test.info().outputPath('progress-strip.png'),
		animations: 'disabled'
	});
	await page.getByTestId('practice-progress-toggle').click();

	// Wrap up triggers practice_summary recap card with all three follow-up buttons.
	await page.getByTestId('practice-wrap-up').click();
	await expect(page.getByTestId('practice-wrap-up-line')).toBeVisible();
	const summary = page.getByTestId('practice-summary-card');
	await expect(summary).toBeVisible();
	await summary.evaluate((el) => el.scrollIntoView({ block: 'start' }));
	await expect(summary.getByTestId('practice-debrief-chat')).toBeInViewport();
	await expect(summary.getByTestId('practice-summary-solid')).toContainText('Power rule');
	await expect(summary.getByTestId('practice-again')).toBeVisible();
	await expect(summary.getByTestId('practice-remedial-teach')).toBeVisible();
	await expect(summary.getByTestId('practice-debrief-chat')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('summary-card.png'),
		animations: 'disabled'
	});
});

test.describe('on a phone', () => {
	test.use({ viewport: { width: 360, height: 780 }, hasTouch: true, isMobile: true });

	test('recap actions never overlap active Scroll to bottom across narrow widths and scroll positions', async ({
		page
	}) => {
		await page.goto('/session/new?mode=practice');
		await page
			.getByRole('textbox', { name: 'What do you want to learn?' })
			.fill('Practice calculus rules');
		await page.getByRole('button', { name: 'Send', exact: true }).tap();
		await expect(page).toHaveURL(/\/session\/(?!new)[^/]+$/);

		const dock = page.getByTestId('practice-dock');
		const field = dock.getByRole('textbox', { name: 'Your thinking' });
		await expect(dock).toContainText('sin');

		await field.fill('Outer derivative is cos(x^2)');
		await page.getByTestId('practice-action-hint').tap();
		await expect(page.getByText(/inner function/)).toBeVisible();

		await field.fill('With respect to x?');
		await page.getByTestId('practice-action-ask').tap();
		await expect(page.getByText(/with respect to/)).toBeVisible();

		await page.getByTestId('practice-action-more').tap();
		await page.getByTestId('practice-action-step-down').tap();
		await expect(dock).toContainText('x^3');

		await field.fill('3x^2');
		await dock.getByRole('button', { name: 'Submit thinking' }).tap();
		await expect(page.getByTestId('conclude-outcome')).toHaveText('Solved');

		await page.getByTestId('next-problem').tap();
		await expect(dock).toContainText('e^x');
		await page.getByTestId('practice-action-more').tap();
		await page.getByTestId('practice-action-show-solution').tap();
		await expect(page.getByTestId('conclude-outcome').last()).toHaveText('Surrendered');

		await page.getByTestId('practice-wrap-up').tap();
		const summary = page.getByTestId('practice-summary-card');
		await expect(summary).toBeVisible();

		const toBottom = page.getByRole('button', { name: 'Scroll to bottom' });
		const viewport = page.locator('[data-slot="message-scroller-viewport"]');
		const actionIds = [
			'practice-debrief-chat',
			'practice-again',
			'practice-remedial-teach'
		] as const;

		for (const width of [320, 360, 390]) {
			await page.setViewportSize({ width, height: 780 });
			// A real gesture: the transcript follows the end until the learner scrolls away.
			await viewport.hover();
			await page.mouse.wheel(0, -200);
			await expect(toBottom).toHaveAttribute('data-active', 'true');
			const metrics = await viewport.evaluate((el) => ({
				maxScroll: el.scrollHeight - el.clientHeight
			}));
			const targets = [
				Math.max(0, metrics.maxScroll - 320),
				Math.max(0, metrics.maxScroll - 220),
				Math.max(0, metrics.maxScroll - 140)
			];
			for (const scrollTop of targets) {
				await viewport.evaluate((el, y) => {
					el.scrollTop = y;
				}, scrollTop);
				await expect(toBottom).toHaveAttribute('data-active', 'true');
				const bBox = (await toBottom.boundingBox())!;
				expect(bBox.width).toBeGreaterThanOrEqual(40);
				for (const id of actionIds) {
					const aBox = (await summary.getByTestId(id).boundingBox())!;
					const overlaps =
						aBox.x < bBox.x + bBox.width &&
						aBox.x + aBox.width > bBox.x &&
						aBox.y < bBox.y + bBox.height &&
						aBox.y + aBox.height > bBox.y;
					expect(
						overlaps,
						`${id} at ${width}px (scrollTop=${scrollTop}) must not be overlapped by Scroll to bottom`
					).toBe(false);
				}
			}
			await summary.evaluate((el) => el.scrollIntoView({ block: 'start' }));
			await expect(toBottom).toHaveAttribute('data-active', 'true');
			if (width === 320 || width === 360) {
				await page.screenshot({
					path: test.info().outputPath(`phone-summary-${width}.png`),
					animations: 'disabled'
				});
			}
		}
	});
});
