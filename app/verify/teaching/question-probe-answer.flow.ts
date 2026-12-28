import { test, expect } from '../fixtures';
import { optionName, pasteImage, selectOption, startLesson } from '../questions';

test.use({ script: 'verify/scripts/question-probe-answer.json' });

test('question-probe-answer', async ({ page, request }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	const row = page.getByRole('link', { name: /Derivatives and slope/ });
	await expect(row).toContainText('Waiting for input');
	await expect(dock).toContainText('What is the slope of a horizontal line?');
	await expect(dock.getByText('↵ submits · ⇧↵ newline', { exact: true })).toBeVisible();
	await expect(dock.getByRole('button', { name: 'Choose model' })).toBeVisible();
	await expect(dock.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
	await expect(page.getByText('Let’s start with the slope of a straight line.')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Retry question' })).toHaveCount(0);
	await expect(page.getByRole('textbox', { name: 'What do you want to learn?' })).toHaveCount(0);
	const letters = dock.locator('[data-option-letter]');
	await expect(letters).toHaveText(['A', 'B', 'C']);
	await expect(
		dock.getByRole('button', { name: "I don't know" }).locator('[data-option-letter]')
	).toHaveCount(0);
	await selectOption(page, 'Zero');
	const zeroLetter = (await dock
		.getByRole('radio', { name: optionName('Zero') })
		.locator('[data-option-letter]')
		.textContent())!;
	await expect(dock.getByRole('button', { name: 'Submit answer' })).toBeEnabled();
	await page.screenshot({ path: test.info().outputPath('dock.png'), animations: 'disabled' });
	await expect(dock.getByTestId('confidence-value')).toHaveText('90%');
	await page.keyboard.press('ArrowLeft');
	await expect(dock.getByTestId('confidence-value')).toHaveText('70%');
	const thinking = dock.getByRole('textbox', { name: 'Your thinking' });
	await thinking.fill('The height does not change.');
	await pasteImage(thinking);
	await expect(dock.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	await expect(dock.getByRole('button', { name: 'Attach image' })).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('dock-image.png'),
		animations: 'disabled'
	});

	// Leaving the lesson and reopening the app both keep the whole unsent answer.
	const lessonUrl = page.url();
	const expectKeptAnswer = async () => {
		await expect(dock.getByRole('radio', { name: optionName('Zero') })).toBeChecked();
		await expect(dock.getByTestId('confidence-value')).toHaveText('70%');
		await expect(thinking).toHaveText('The height does not change.');
		await expect(dock.getByTestId('composer-image')).toHaveAttribute('data-status', 'ready');
	};
	await page.getByRole('link', { name: 'New session' }).click();
	await expect(page).toHaveURL(/\/session\/new/);
	await row.click();
	await expect(page).toHaveURL(lessonUrl);
	await expectKeptAnswer();
	await page.reload();
	await expectKeptAnswer();
	await page.screenshot({
		path: test.info().outputPath('answer-after-reload.png'),
		animations: 'disabled'
	});
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	const card = page.getByTestId('answered-card');
	await expect(card.getByText('correct', { exact: true })).toBeVisible();
	await expect(card.getByTestId('answered-confidence')).toHaveText(/^Your confidence\s+70%$/);
	await expect(card.locator('[data-option-letter]')).toHaveText(['A', 'B', 'C']);
	await expect(
		card
			.locator('div.rounded-lg', { has: page.getByText('Zero', { exact: true }) })
			.locator('[data-option-letter]')
	).toHaveText(zeroLetter);
	const id = new URL(page.url()).pathname.split('/').at(-1)!;
	const saved = await (await request.get(`/api/sessions/${id}`)).json();
	const result = saved.entries.find(
		(entry: { kind: string; is_error?: boolean }) => entry.kind === 'tool_result' && !entry.is_error
	);
	const compact = JSON.parse(result.text);
	expect(compact.answers).toEqual([
		{ index: expect.any(Number), label: 'Zero', letter: zeroLetter }
	]);
	expect(Object.keys(compact.optionOrder).sort()).toEqual(['A', 'B', 'C']);
	expect(Object.values(compact.optionOrder).sort()).toEqual([1, 2, 3]);
	expect(compact.optionOrder[zeroLetter]).toBe(1);
	expect(result.details.option_order).toEqual(compact.optionOrder);
	await card.getByText('Your thinking').click();
	await expect(card.getByText('The height does not change.')).toBeVisible();
	const answerImage = card.getByTestId('message-image');
	await expect(answerImage).toHaveCount(1);
	await expect
		.poll(() =>
			answerImage.locator('img').evaluate((image: HTMLImageElement) => image.naturalWidth)
		)
		.toBeGreaterThan(0);
	expect(result.details.images).toHaveLength(1);
	await page.screenshot({
		path: test.info().outputPath('answered-image.png'),
		animations: 'disabled'
	});
	await card.getByRole('button', { name: 'Explanation', exact: true }).click();
	await expect(card.getByText('The height is constant, so the slope is zero.')).toBeVisible();
	await page.evaluate(() => document.documentElement.classList.remove('dark'));
	await card.screenshot({
		path: test.info().outputPath('answered-light.png'),
		animations: 'disabled'
	});
	await page.evaluate(() => document.documentElement.classList.add('dark'));
	await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
	await expect(page.getByText(/This is the derivative of a constant/)).toBeInViewport();
	await expect(row).toContainText('just now');
	await expect(row).not.toContainText('Waiting for input');
});
