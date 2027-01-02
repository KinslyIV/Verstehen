import { test, expect } from '../fixtures';
import { askSideQuestion, sideThread, startTaughtLesson } from '../side-chat';
import { sendLessonMessage } from '../teaching';
import type { Page } from '@playwright/test';

test.use({ script: 'verify/scripts/side-chat-share.json' });

function openFirstThread(page: Page) {
	return page.getByTestId('side-conversation-button').first().click();
}

test('side-chat-share keeps a private draft through reload', async ({ page }, testInfo) => {
	const toggle = page.getByTestId('side-share-toggle');
	await startTaughtLesson(page, 'A derivative describes how quickly');
	await openFirstThread(page);
	await expect(toggle).toBeChecked();
	await page.screenshot({ path: testInfo.outputPath('on-by-default.png') });
	await page.getByText('Send to main').click();
	await expect(toggle).not.toBeChecked();
	await expect(page.getByTestId('side-share-hint')).toContainText('stay here');

	// Reopening the app keeps the unsent side question and its Send to main choice.
	const field = sideThread(page).getByRole('textbox');
	await field.fill('What is a tan');
	await page.reload();
	await openFirstThread(page);
	await expect(field).toHaveText('What is a tan');
	await expect(toggle).not.toBeChecked();
	await page.screenshot({ path: testInfo.outputPath('draft-after-reload.png') });
	await askSideQuestion(page, 'What is a tangent?');
	await expect(sideThread(page).getByTestId('side-helper-message')).toContainText(
		'touches the curve'
	);
	await expect(toggle).not.toBeChecked();
	await page.screenshot({ path: testInfo.outputPath('off-answered.png') });
});

test('side-chat-share delivers only after sharing is enabled', async ({ page, request }) => {
	const toggle = page.getByTestId('side-share-toggle');
	const sessionUrl = () => `/api/sessions/${page.url().split('/').pop()}`;
	const sideMarkers = async () => {
		const { entries } = await (await request.get(sessionUrl())).json();
		return entries
			.filter((entry: { marker_type?: string }) => entry.marker_type === 'side-question')
			.map((entry: { content: string }) => entry.content);
	};

	await startTaughtLesson(page, 'A derivative describes how quickly');
	await openFirstThread(page);
	await toggle.click();
	await expect(toggle).not.toBeChecked();
	await askSideQuestion(page, 'What is a tangent?');
	await expect(sideThread(page).getByTestId('side-helper-message')).toContainText(
		'touches the curve'
	);

	await sendLessonMessage(page, 'Ready to go on');
	await expect(page.getByText('Let us compute one slope together.')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
	expect(await sideMarkers()).toEqual([]);

	await page.reload();
	await openFirstThread(page);
	await expect(sideThread(page).getByTestId('side-helper-message')).toBeVisible();
	await expect(toggle).not.toBeChecked();
	await toggle.click();
	await expect(toggle).toBeChecked();
	await expect(page.getByTestId('side-share-hint')).toContainText('next eligible request');
	await expect
		.poll(async () => {
			const { threads } = await (await request.get(`${sessionUrl()}/side-chats`)).json();
			return threads[0].share_with_tutor;
		})
		.toBe(true);
	expect(await sideMarkers()).toEqual([]);

	await sendLessonMessage(page, 'And then?');
	await expect(page.getByText('Your tangent question fits right here.')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeVisible();
	expect(await sideMarkers()).toEqual([
		expect.stringContaining('Learner:\nWhat is a tangent?'),
		expect.stringContaining('Helper:\nA **tangent** touches the curve')
	]);
	await page.reload();
	await openFirstThread(page);
	await expect(toggle).toBeChecked();
});
