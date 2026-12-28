import { copyFile, mkdir, writeFile } from 'node:fs/promises';
import { test, expect } from '../fixtures';
import { openJobsTab } from '../jobs';
import { writePdf } from '../files';
import { createSession } from '../compaction';
import { selectOption } from '../questions';

test.use({
	viewport: { width: 1440, height: 1080 },
	script: async ({ client }, use, info) => {
		await mkdir(info.outputDir, { recursive: true });
		const paths = ['notes.pdf', 'examples.pdf'].map((name) => info.outputPath(name));
		await writePdf(paths[0], ['Horizontal lines have zero slope.']);
		await copyFile(paths[0], paths[1]);
		const readers = (attempt: string) =>
			paths.map((path, i) => ({
				name: 'pdf',
				id: attempt + i,
				arguments: { path, question: 'What is the slope?' }
			}));
		const script = info.outputPath(`readers-${client}.json`);
		await writeFile(
			script,
			JSON.stringify([
				{ role: 'teacher', text: 'I’ll check both documents.', tool_calls: readers('first') },
				{
					role: 'teacher',
					tool_calls: [
						{
							name: 'probe',
							arguments: {
								question: 'What is the slope of a horizontal line?',
								options: [
									{ label: 'Zero', value: 'zero' },
									{ label: 'One', value: 'one' }
								],
								correctAnswer: 'zero',
								explanation: 'Its height is constant.'
							}
						}
					]
				},
				{ role: 'pdfReader', delay_ms: 1200, error: 'Reader usage limit reached' },
				{ role: 'pdfReader', delay_ms: 1200, error: 'Reader usage limit reached' },
				{ role: 'teacher', text: 'I’ll try both files again.', tool_calls: readers('retry') },
				{ role: 'teacher', delay_ms: 1500, text: 'The slope is zero.' },
				...Array.from({ length: 4 }, () => ({
					role: 'pdfReader',
					text: 'The line is horizontal.'
				})),
				{ role: 'teacher', text: 'Both documents agree.' },
				{ role: 'teacher', text: 'Both files are ready.' }
			])
		);
		await use(script);
	}
});

test('job-failure-timing', async ({ page, request }, info) => {
	const id = await createSession(request, 'Check two PDFs');
	const started = await request.post(`/api/sessions/${id}/input`, {
		data: { type: 'text', text: 'Check my two PDFs about slope.' }
	});
	expect(started.ok()).toBe(true);
	await page.goto(`/session/${id}`);
	const dock = page.getByTestId('question-dock');
	await expect(dock).toBeVisible();
	const failures = page.getByTestId('dispatch-settled').filter({ hasText: 'failed' });
	await expect(failures).toHaveCount(2);
	for (const row of await failures.all()) {
		await row.locator('summary').click();
		await expect(row.getByText(/Reader usage limit reached/)).toBeVisible();
	}
	await expect(dock).toBeVisible();
	await page.screenshot({ path: info.outputPath('before-answer.png'), animations: 'disabled' });
	await selectOption(page, 'Zero');
	await dock.getByRole('textbox', { name: 'Your thinking' }).fill('Please retry both PDFs.');
	await dock.getByRole('button', { name: 'Submit answer' }).click();
	const attempts = page.getByTestId('dispatch-settled').or(page.getByTestId('answered-card'));
	await expect(attempts).toHaveText([
		/Reader usage limit reached/,
		/Reader usage limit reached/,
		/What is the slope of a horizontal line/,
		/finished/,
		/finished/
	]);
	await expect(page.getByTestId('pdf-complete-badge')).toHaveCount(2);
	await expect(page.getByTestId('pdf-brief-card').filter({ hasText: 'failed' })).toHaveCount(0);
	const { entries } = await (await request.get(`/api/sessions/${id}`)).json();
	expect(
		entries.filter(
			(entry: { marker_type?: string; content?: string }) =>
				entry.marker_type === 'subagent-steer' &&
				entry.content?.includes('Reader usage limit reached')
		)
	).toHaveLength(2);
	await page.screenshot({ path: info.outputPath('after-retry.png'), animations: 'disabled' });

	await page.reload();
	await openJobsTab(page);
	const rows = page.getByTestId('job-row');
	await expect(rows).toHaveText([/Finished/, /Finished/, /Failed/, /Failed/]);
	await expect(rows.filter({ hasText: 'notes.pdf' })).toHaveCount(2);
	await expect(page.getByTestId('job-end')).toHaveCount(0);
	await rows.filter({ hasText: 'Failed' }).first().getByRole('button').click();
	await expect(page.getByTestId('job-detail')).toContainText('Reader usage limit reached');
});
