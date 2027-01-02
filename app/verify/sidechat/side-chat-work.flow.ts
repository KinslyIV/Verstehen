import { test, expect } from '../fixtures';
import { seedTeaching, useDemoBrowser } from '../jobs';
import { askSideQuestion, sideThread } from '../side-chat';
import { sendLessonMessage } from '../teaching';

test.use({ script: 'verify/scripts/side-chat-work.json' });

test('side-chat-work', async ({ page, request, appendEntries }, testInfo) => {
	await useDemoBrowser(request);
	const id = await seedTeaching(request, appendEntries, 'Changes and slopes');
	await page.goto(`/session/${id}`);
	await sendLessonMessage(page, 'Teach slopes');
	await expect(page.getByTestId('question-dock')).toBeVisible();
	const before = await (await request.get(`/api/sessions/${id}`)).json();
	await page.getByTestId('side-conversation-button').last().click();
	await expect(sideThread(page)).toBeVisible();
	await askSideQuestion(page, 'Build an interactive illustration without answering the question.');
	const demo = sideThread(page).getByTestId('side-job-result');
	await expect(demo).toBeVisible({ timeout: 30_000 });
	await expect(sideThread(page).getByTestId('side-helper-message')).toContainText(
		'Move the slider'
	);
	await expect(page.getByRole('tab', { name: 'Side chat' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await page.getByRole('button', { name: /^Prediction .* rate of change\? Answer$/ }).click();
	await expect(page.getByTestId('question-dock')).toBeVisible();
	const { entries } = await (await request.get(`/api/sessions/${id}`)).json();
	expect(entries).toEqual(before.entries);
	await page.screenshot({ path: testInfo.outputPath('side-chat-demo.png') });

	await page.getByRole('tab', { name: 'Jobs' }).click();
	const job = page.getByTestId('job-row');
	await expect(job).toContainText('Explore two changes');
	await expect(job).toContainText('Finished');
	await page.screenshot({ path: testInfo.outputPath('side-chat-jobs.png') });
	await page.getByRole('tab', { name: 'Side chat' }).click();

	await demo.getByRole('button', { name: 'Move to panel' }).click();
	const tab = page.getByTestId('lesson-demos-panel');
	await expect(tab).toBeVisible();
	const frame = tab.frameLocator('[data-testid="demo-iframe"]');
	await expect(frame.locator('#b')).toHaveText('6');
	await frame.locator('#slider').fill('4');
	await expect(frame.locator('#b')).toHaveText('8');
	await page.screenshot({ path: testInfo.outputPath('side-chat-demo-docked.png') });
});
