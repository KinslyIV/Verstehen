import { test, expect } from '../fixtures';
import { confirmRevert, openRevert } from '../revert';
import { askSideQuestion, sideThread, startTaughtLesson } from '../side-chat';
import { sendLessonMessage } from '../teaching';

test.use({ script: 'verify/scripts/side-chat-revert.json' });

test('side-chat-revert', async ({ page, request }, testInfo) => {
	await startTaughtLesson(page, 'A derivative describes how quickly');
	await page.getByTestId('side-conversation-button').first().click();
	const side = sideThread(page);
	const questions = side.getByTestId('side-learner-message');
	const answers = side.getByTestId('side-helper-message');
	const input = side.getByTestId('side-thread-input');
	await askSideQuestion(page, 'What is a tangent?');
	await expect(answers).toHaveCount(1);
	await askSideQuestion(page, 'What is a secant?');
	await expect(answers).toHaveCount(2);

	// Reverting the second question keeps the first and the lesson.
	await input.fill('An unsent side question');
	const dialog = await openRevert(page, questions.nth(1));
	await expect(dialog.getByTestId('revert-losses').getByRole('listitem')).toHaveText([
		'2 side messages',
		'Your unsent side question (text)'
	]);
	await page.screenshot({ path: testInfo.outputPath('confirm.png'), animations: 'disabled' });
	await confirmRevert(dialog);
	await expect(questions).toHaveCount(1);
	await expect(answers).toHaveCount(1);
	await expect(input).toHaveValue('What is a secant?');
	await expect(input).toBeFocused();
	await page.screenshot({ path: testInfo.outputPath('restored.png'), animations: 'disabled' });

	// A running answer is discarded with its question.
	await askSideQuestion(page, 'What is a chord?');
	await expect(side.getByTestId('side-streaming-answer')).toBeVisible();
	await confirmRevert(await openRevert(page, questions.nth(1)));
	await expect(side.getByTestId('side-streaming-answer')).toHaveCount(0);
	await expect(input).toHaveValue('What is a chord?');
	await expect(questions).toHaveCount(1);

	// The tutor hears only what is left of the side thread.
	await sendLessonMessage(page, 'Go on');
	await expect(page.getByText('Your tangent question fits right here.')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
	const url = `/api/sessions/${page.url().split('/').pop()}`;
	const { entries } = await (await request.get(url)).json();
	const told = entries
		.filter((entry: { marker_type?: string }) => entry.marker_type === 'side-question')
		.map((entry: { content: string }) => entry.content)
		.join('\n');
	expect(told).toContain('What is a tangent?');
	expect(told).not.toMatch(/secant|chord/);

	// Reverting the opening message removes the side thread anchored to the deleted reply.
	await page.getByTestId('side-conversation-button').first().click();
	await input.fill('An unsent side question');
	const opening = page.locator('[data-slot="message"]', { hasText: 'Derivatives' });
	const all = await openRevert(page, opening);
	await expect(all.getByTestId('revert-losses')).toContainText('1 side thread');
	await expect(all.getByTestId('revert-losses')).toContainText(
		'Unsent side questions in deleted side threads (text)'
	);
	await page.screenshot({ path: testInfo.outputPath('confirm-all.png'), animations: 'disabled' });
	await confirmRevert(all);
	await expect(questions).toHaveCount(0);
	expect((await (await request.get(`${url}/side-chats`)).json()).threads).toEqual([]);
});
