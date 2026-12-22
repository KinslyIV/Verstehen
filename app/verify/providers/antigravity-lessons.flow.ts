import { test, expect } from '../fixtures';
import { selectOption } from '../questions';

test.use({ script: 'verify/scripts/antigravity-chat.json', fakeAntigravity: true });

test('antigravity-lessons', async ({ page, request }) => {
	await page.goto('/session/new');
	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const dialog = page.getByTestId('settings-dialog');
	await dialog.getByRole('button', { name: 'Models', exact: true }).click();
	for (const [label, slot] of [
		['Choose Main model', 'strong'],
		['Choose Cheap model', 'cheap'],
		['Choose Vision model', 'vision']
	] as const) {
		await dialog.getByRole('button', { name: label }).click();
		const menu = page.getByLabel('Model menu');
		await menu.getByRole('searchbox', { name: 'Search models' }).fill('gemini');
		const saved = page.waitForResponse(
			(response) =>
				response.url().endsWith(`/api/settings/models/${slot}`) &&
				response.request().method() === 'PUT'
		);
		await menu.getByRole('button', { name: 'Gemini 4 Neon', exact: true }).click();
		expect((await saved).ok()).toBe(true);
		await expect
			.poll(async () => (await (await request.get('/api/settings')).json()).models[slot].account)
			.toBe('antigravity');
		if (slot === 'strong') {
			await page.screenshot({
				path: test.info().outputPath('default-main.png'),
				animations: 'disabled'
			});
		}
		await page.keyboard.press('Escape');
	}
	await page.keyboard.press('Escape');
	await page.goto('/session/new?mode=teach');
	await expect(page.getByRole('button', { name: 'Choose model', exact: true })).toHaveText(
		/Gemini 4 Neon/
	);
	const question = {
		question: 'Which planet is closest to the Sun?',
		options: [
			{ label: 'Mercury', value: 'a' },
			{ label: 'Venus', value: 'b' }
		],
		correctAnswer: 'a',
		explanation: 'Mercury has the smallest orbit.'
	};
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill(`CALL probe ${JSON.stringify(question)}\nSAY This must not appear.`);
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	const dock = page.getByTestId('question-dock');
	await expect(dock).toContainText(question.question);
	await expect(page.getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0);
	await expect(page.getByText('This must not appear.', { exact: true })).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('teaching-question.png'),
		animations: 'disabled'
	});
	await selectOption(page, 'Mercury');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(
		page.getByTestId('answered-card').getByText('correct', { exact: true })
	).toBeVisible();
	await expect(
		page.locator('p', { hasText: 'Fake agy heard: Result of probe (success):' })
	).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('teaching-answer.png'),
		animations: 'disabled'
	});
	await page.goto('/session/new?mode=practice');
	await expect(page.getByRole('button', { name: 'Choose model', exact: true })).toHaveText(
		/Gemini 4 Neon/
	);
	await page
		.getByRole('textbox', { name: 'What do you want to learn?' })
		.fill(
			'CALL problem {"statement":"Differentiate x squared.","mode":"recall","modelSolution":"2x"}\nSAY This must not appear.'
		);
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page.getByTestId('practice-dock')).toContainText('Differentiate x squared.');
	await expect(page.getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0);
	await expect(page.getByText('This must not appear.', { exact: true })).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('practice-problem.png'),
		animations: 'disabled'
	});
});
