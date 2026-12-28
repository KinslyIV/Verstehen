import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { test, expect } from '../fixtures';
import { expectSubmitInsideDock, pasteImage } from '../questions';

test.use({
	script: async ({ client }, use, info) => {
		const replies = JSON.parse(
			await readFile(new URL('../scripts/practice-session.json', import.meta.url), 'utf8')
		);
		replies[0].tool_calls.unshift({
			name: 'show_image',
			arguments: {
				path: fileURLToPath(
					new URL('../../android/app/src/main/res/mipmap-mdpi/ic_launcher.png', import.meta.url)
				),
				caption: 'Practice reference image'
			}
		});
		const script = info.outputPath(`practice-session-${client}-script.json`);
		await mkdir(info.outputDir, { recursive: true });
		await writeFile(script, JSON.stringify(replies));
		await use(script);
	}
});

test('practice-session', async ({ page, request }) => {
	await page.goto('/session/new?mode=practice');
	await expect(page.getByTestId('kind-practice')).toHaveAttribute('aria-current', 'page');
	await page.getByRole('textbox', { name: 'What do you want to learn?' }).fill('The power rule');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/(?!new)[^/]+$/);
	const id = new URL(page.url()).pathname.split('/').at(-1)!;

	const dock = page.getByTestId('practice-dock');
	await expect(dock).toContainText('Differentiate');
	await expect(dock.getByRole('textbox', { name: 'Your thinking' })).toBeVisible();
	await expect(page.getByTestId('phase-chip')).toHaveText(/Practice/);
	await expect(page.getByTestId('coverage-ring')).toHaveCount(0);
	await expect(page.getByTestId('problem-card')).toHaveCount(1);
	await expect(page.getByRole('link', { name: /Problem waiting/ })).toBeVisible();
	const image = page.getByRole('img', { name: 'Practice reference image' });
	await expect(image).toBeVisible();
	const caption = page.getByTestId('image-card').locator('figcaption');
	await expect(caption).toContainText('ic_launcher.png');
	expect((await caption.boundingBox())!.height).toBeLessThan(75);
	await page.screenshot({ path: test.info().outputPath('posed.png'), animations: 'disabled' });

	// The problem has a tick on the turn rail that jumps to its card.
	const ticks = page.getByTestId('turn-minimap').getByTestId('turn-tick');
	await expect(ticks).toHaveCount(2);
	await ticks.first().click();
	await ticks.last().click();
	await expect(page.getByTestId('problem-card')).toBeInViewport({ ratio: 1 });
	await expect(ticks.last()).toHaveAttribute('data-active', 'true');

	// Reloading an open problem keeps the dock and starts no continue turn.
	await page.reload();
	await expect(dock).toContainText('Differentiate');
	await expect(image).toBeVisible();
	const reloaded = await (await request.get(`/api/sessions/${id}`)).json();
	expect(reloaded.turn_in_flight).toBe(false);
	expect(
		reloaded.entries.filter((entry: { kind: string }) => entry.kind === 'assistant')
	).toHaveLength(1);

	// Scrolling up collapses the dock to its bar and keeps the draft.
	const field = dock.getByRole('textbox', { name: 'Your thinking' });
	const desktop = page.viewportSize()!;
	await page.setViewportSize({ width: desktop.width, height: 500 });
	const viewport = page.getByLabel('Conversation');
	const bar = page.getByTestId('practice-dock-bar');
	await expect(async () => {
		if (await bar.isVisible()) await bar.click();
		await expect(dock).toBeVisible({ timeout: 500 });
	}).toPass();
	await field.fill('Bring down the exponent');
	await viewport.hover({ position: { x: 50, y: 45 } });
	await page.mouse.wheel(0, -900);
	await expect(bar).toBeVisible();
	await expect(dock).toBeHidden();
	await page.screenshot({ path: test.info().outputPath('collapsed.png'), animations: 'disabled' });
	await bar.click();
	await expect(field).toHaveText('Bring down the exponent');

	// Reopening the app keeps the unsent thinking.
	await page.reload();
	await expect(async () => {
		if (await bar.isVisible()) await bar.click();
		await expect(dock).toBeVisible({ timeout: 500 });
	}).toPass();
	await expect(field).toHaveText('Bring down the exponent');
	await page.screenshot({
		path: test.info().outputPath('thinking-after-reload.png'),
		animations: 'disabled'
	});

	await page.setViewportSize({ width: 360, height: 780 });
	await expect(page.getByTestId('phone-heading')).toBeVisible();
	await expect(field).toBeInViewport({ ratio: 1 });
	await expect(field).toHaveText('Bring down the exponent');
	await expect(dock.getByText(/Differentiate/)).toBeInViewport();
	await expectSubmitInsideDock(dock);
	await page.screenshot({
		path: test.info().outputPath('phone-practice.png'),
		animations: 'disabled'
	});
	await page.setViewportSize(desktop);
	await expect(page.getByTestId('phone-heading')).toBeHidden();
	await expect(field).toHaveText('Bring down the exponent');

	// Esc opens the discard confirmation; Cancel keeps the problem.
	await page.keyboard.press('Escape');
	const discard = page.getByRole('dialog', { name: 'Discard this problem?' });
	await expect(discard).toContainText('no solution is revealed');
	await page.screenshot({ path: test.info().outputPath('discard.png'), animations: 'disabled' });
	await discard.getByRole('button', { name: 'Cancel' }).click();
	await expect(dock).toBeVisible();

	// Selecting the problem offers to quote it.
	await dock.getByText(/Differentiate/).click({ clickCount: 3 });
	await page.getByTestId('selection-toolbar').getByRole('button', { name: 'Ask' }).click();
	await expect(page.getByTestId('dock-references')).toContainText('say which rule');
	await page.screenshot({ path: test.info().outputPath('problem-quote.png') });
	await page.getByRole('button', { name: 'Remove reference Tutor quote' }).click();

	// Submitting thinking with a pasted image concludes the problem and reveals the solution.
	await field.fill('Bring down the exponent: $3x^2$, the power rule.');
	await pasteImage(field, '#16a34a');
	await expect(dock.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await page.screenshot({
		path: test.info().outputPath('thinking-image.png'),
		animations: 'disabled'
	});
	await field.press('Enter');
	const thinkingCard = page.getByTestId('thinking-card');
	await expect(thinkingCard).toContainText('the power rule');
	await expect(thinkingCard.getByTestId('message-image')).toHaveCount(1);
	const conclusion = page.getByTestId('conclude-card');
	await expect(conclusion).toContainText('You named the power rule');
	await expect(page.getByTestId('conclude-outcome')).toHaveText('Solved');
	await expect(page.getByTestId('model-solution')).toContainText('bring the exponent down');
	await expect(dock).toHaveCount(0);
	await expect(page.getByTestId('next-problem')).toBeVisible();
	await conclusion.getByTestId('metadata-toggle').click();
	await expect(page.getByTestId('metadata-box')).toContainText('untagged');
	await page.screenshot({ path: test.info().outputPath('concluded.png'), animations: 'disabled' });
	await page.keyboard.press('Escape');
	await expect(page.getByTestId('metadata-box')).toHaveCount(0);

	// Next problem poses a second problem.
	await page.getByTestId('next-problem').click();
	await expect(page.getByTestId('practice-next-line')).toBeVisible();
	await expect(dock).toContainText('5x^4');
	await page.screenshot({ path: test.info().outputPath('second.png'), animations: 'disabled' });

	// Discarding it needs no turn; Enter on the empty composer moves on and records the dismissal.
	await page.keyboard.press('Escape');
	await page
		.getByRole('dialog', { name: 'Discard this problem?' })
		.getByRole('button', { name: 'Discard' })
		.click();
	await expect(dock).toHaveCount(0);
	await expect(page.getByTestId('next-problem')).toBeVisible();
	await page.getByRole('textbox', { name: 'What do you want to learn?' }).press('Enter');
	await expect(page.getByText('Problem dismissed.')).toBeVisible();
	await expect(dock).toContainText('x^2 + x');
	const saved = await (await request.get(`/api/sessions/${id}`)).json();
	expect(saved.kind).toBe('practice');
	expect(saved.coverage).toBeNull();
	expect(saved.turn_in_flight).toBe(false);
	const thinkingMarker = saved.entries.find(
		(entry: { marker_type?: string }) => entry.marker_type === 'practice-thinking'
	);
	expect(thinkingMarker.details.images).toHaveLength(1);
	await page.screenshot({ path: test.info().outputPath('dismissed.png'), animations: 'disabled' });
});
