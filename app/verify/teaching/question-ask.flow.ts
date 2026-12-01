import { expect, test } from '../fixtures';
import { startLesson } from '../questions';

test.use({ script: 'verify/scripts/question-ask.json' });

test('question-ask', async ({ page, request }) => {
	await startLesson(page);
	const dock = page.getByTestId('question-dock');
	await expect(dock.getByText('Which example should we use?')).toBeVisible();
	await expect(dock.locator('[data-option-letter]')).toHaveText(['A', 'B']);
	await expect(dock.getByRole('radio').first()).toContainText('A bike');
	const other = dock.getByRole('textbox', { name: 'Type your own answer' });
	await other.fill('A train');
	await expect(dock.getByRole('button', { name: 'Other…' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await other.press('Escape');
	await expect(other).not.toBeFocused();
	await expect(page.getByRole('dialog')).toHaveCount(0);
	await dock.getByRole('textbox', { name: 'Your thinking' }).fill('Train speeds are familiar.');
	await other.press('Enter');
	const card = page.getByTestId('answered-card').first();
	await expect(card).toContainText('“A train”');
	await expect(card.locator('[data-option-letter]')).toHaveText(['A', 'B']);
	const id = new URL(page.url()).pathname.split('/').at(-1)!;
	const saved = await (await request.get(`/api/sessions/${id}`)).json();
	const result = saved.entries.find((entry: { kind: string }) => entry.kind === 'tool_result');
	expect(JSON.parse(result.text)).toMatchObject({
		kind: 'ask',
		optionOrder: { A: 1, B: 2 },
		other: 'A train'
	});
	await card.getByText('Your thinking').click();
	await expect(card.getByText('Train speeds are familiar.')).toBeVisible();
	await expect(dock.getByText('What would you like to calculate?')).toBeVisible();
	await expect(dock.locator('[data-option-letter]')).toHaveCount(0);
	await dock.getByRole('textbox', { name: 'Your answer' }).fill('The change in speed');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	await expect(page.getByTestId('answered-card').last()).toContainText('“The change in speed”');
	await expect(
		page.getByTestId('answered-card').last().locator('[data-option-letter]')
	).toHaveCount(0);
	await expect(page.getByText('Let’s work through that example.')).toBeInViewport();
});
