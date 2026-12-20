import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { selectOption, startLesson } from '../questions';
import { sendLessonMessage } from '../teaching';

test.use({ script: 'verify/scripts/lesson-quotes.json' });

async function selectTutorText(page: Page, text: string) {
	await page.evaluate((wanted) => {
		const holder = [...document.querySelectorAll('[data-source-entry-id]')].find((element) =>
			element.textContent?.includes(wanted)
		)!;
		const walker = document.createTreeWalker(holder, NodeFilter.SHOW_TEXT);
		let node = walker.nextNode()!;
		while (!node.textContent?.includes(wanted)) node = walker.nextNode()!;
		const range = document.createRange();
		range.setStart(node, node.textContent!.indexOf(wanted));
		range.setEnd(node, node.textContent!.indexOf(wanted) + wanted.length);
		window.getSelection()!.removeAllRanges();
		window.getSelection()!.addRange(range);
	}, text);
	await expect(page.getByTestId('selection-toolbar')).toBeVisible();
}

test('lesson-quotes', async ({ page, request }) => {
	await startLesson(page, 'Derivatives');
	await expect(page.getByText('What do you already know about slope?')).toBeVisible();

	await selectTutorText(page, 'how quickly a quantity changes');
	const toolbar = page.getByTestId('selection-toolbar');
	await expect(toolbar.getByRole('button', { name: 'Ask', exact: true })).toBeEnabled();
	await expect(toolbar.getByRole('button', { name: 'Side chat' })).toBeEnabled();
	await page.screenshot({ path: test.info().outputPath('selection-toolbar.png') });
	await toolbar.getByRole('button', { name: 'Ask', exact: true }).click();
	const chips = page.getByTestId('composer-references');
	await expect(chips).toContainText('Tutor quote');
	await expect(chips).toContainText('how quickly a quantity changes');
	await expect(page.getByRole('textbox', { name: 'What do you want to learn?' })).toBeFocused();
	await page.screenshot({ path: test.info().outputPath('composer-chip.png') });

	await sendLessonMessage(page, 'Why does that matter?');
	const messageCard = page.getByTestId('message-reference');
	await expect(messageCard).toContainText('Tutor quote');
	await expect(messageCard).toContainText('how quickly a quantity changes');
	await expect(page.getByTestId('question-dock')).toBeVisible();
	await expect(page.getByTestId('composer-references')).toHaveCount(0);
	await page.screenshot({ path: test.info().outputPath('message-card.png') });

	await selectTutorText(page, 'rise over the run');
	await page
		.getByTestId('selection-toolbar')
		.getByRole('button', { name: 'Ask', exact: true })
		.click();
	const dockChips = page.getByTestId('dock-references');
	await expect(dockChips).toContainText('Tutor quote');
	await expect(dockChips).toContainText('rise over the run');
	await expect(page.getByTestId('composer-references')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
	await page.screenshot({ path: test.info().outputPath('dock-chip.png') });

	// A real triple click on the question itself quotes it, without choosing an option.
	const question = 'What is the slope of a horizontal line?';
	await page.getByTestId('question-dock').getByText(question).click({ clickCount: 3 });
	await toolbar.getByRole('button', { name: 'Ask', exact: true }).click();
	await expect(dockChips).toContainText(question);
	await expect(page.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
	await page.screenshot({ path: test.info().outputPath('question-quote.png') });

	await selectOption(page, 'Zero');
	await page.getByRole('button', { name: 'Submit answer' }).click();
	const answered = page.getByTestId('answered-card');
	await expect(answered).toBeVisible();
	await expect(page.getByTestId('dock-references')).toHaveCount(0);
	await expect(page.getByText(/A horizontal line never rises or falls/)).toBeVisible();
	await expect(page.getByTestId('message-reference')).toHaveCount(3);
	await expect(page.getByTestId('message-reference').nth(1)).toContainText('rise over the run');
	await page.screenshot({ path: test.info().outputPath('answered-card.png') });

	// Selecting the tutor's Why explanation on an answered card offers Ask and Side chat.
	const whyText = 'The height is constant, so the slope is zero.';
	await answered.getByRole('button', { name: 'Explanation', exact: true }).click();
	await answered.getByText(whyText).click({ clickCount: 3 });
	await expect(toolbar).toBeVisible();
	await expect(toolbar.getByRole('button', { name: 'Side chat' })).toBeEnabled();
	await toolbar.getByRole('button', { name: 'Ask', exact: true }).click();
	await expect(page.getByTestId('composer-references')).toContainText(whyText);
	await page.screenshot({ path: test.info().outputPath('why-quote.png') });

	const id = new URL(page.url()).pathname.split('/').at(-1)!;
	const { entries } = await (await request.get(`/api/sessions/${id}`)).json();
	const user = entries.find(
		(entry: { kind: string }) => entry.kind === 'user' && entries.indexOf(entry) > 0
	);
	const tutorIds = entries
		.filter((entry: { kind: string }) => entry.kind === 'assistant')
		.map((entry: { entry_id: string }) => entry.entry_id);
	expect(user.references).toEqual([
		{ entry_id: tutorIds[0], quote: 'how quickly a quantity changes' }
	]);
	const result = entries.find(
		(entry: { kind: string; is_error?: boolean }) => entry.kind === 'tool_result' && !entry.is_error
	);
	expect(result.details.references).toEqual([
		{ entry_id: tutorIds[1], quote: 'rise over the run' },
		{ entry_id: tutorIds[1], quote: question }
	]);
	expect(JSON.parse(result.text).quotes).toBe(
		['rise over the run', question]
			.map((quote) => `[Quoted from an earlier tutor message]\n"${quote}"`)
			.join('\n\n')
	);
});
