import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { test, expect } from '../fixtures';
import type { Entry, SyllabusLaunchResult } from '../../src/lib/api/client';
import { fileTreeRow } from '../files';

test.use({
	script: 'verify/scripts/folder-syllabus.json',
	fakeFolderPicker: 'temp',
	viewport: { width: 1600, height: 900 }
});

test('folder-syllabus', async ({ page, request, appendEntries, seedGraph, projectFolder }) => {
	// Point the cheap slot at `fake` so the coverage check uses this flow's scripted reply.
	const modelRes = await request.put('/api/settings/models/cheap', {
		data: { account: 'fake', model: 'fake' }
	});
	expect(modelRes.ok()).toBe(true);

	const folderRes = await request.post('/api/graph/sources', {
		data: { action: 'create-folder', name: 'Data Warehousing', parent_id: null }
	});
	expect(folderRes.ok()).toBe(true);
	const org = (await folderRes.json()).organization as {
		folders: Array<{ id: string; name: string }>;
	};
	const folder = org.folders.find((item) => item.name === 'Data Warehousing')!;
	expect(folder).toBeTruthy();

	const chatRes = await request.post('/api/sessions', {
		data: { title: 'Plan DWH course', kind: 'chat', folder_id: folder.id }
	});
	expect(chatRes.ok()).toBe(true);
	const chatId = ((await chatRes.json()) as { id: string }).id;

	await seedGraph({
		nodes: [
			{
				id: 'n_olap',
				name: 'OLAP vs OLTP',
				statement: 'OLTP optimizes writes; OLAP optimizes analytical reads over history.',
				session: chatId,
				messageId: 'm1'
			},
			{
				id: 'n_star',
				name: 'Fact Table',
				statement: 'A fact table stores numeric measures and foreign keys to dimensions.',
				session: 'other-session',
				messageId: 'm2'
			}
		],
		chains: []
	});

	const proposalCall: Entry[] = [
		{
			kind: 'assistant',
			entry_id: 'a-proposal',
			stop_reason: 'stop',
			parts: [
				{
					type: 'tool_call',
					tool_call_id: 'tc-syl-1',
					tool_name: 'propose_syllabus',
					arguments: {}
				}
			]
		},
		{
			kind: 'tool_result',
			entry_id: 'r-proposal',
			tool_call_id: 'tc-syl-1',
			tool_name: 'propose_syllabus',
			text: 'Syllabus proposal card shown to the learner.',
			is_error: false,
			details: {
				folder_id: folder.id,
				folder_name: 'Data Warehousing',
				title: 'Data Warehousing Exam Prep',
				description: 'Core architecture and ETL pipeline topics.',
				exam_date: '2026-12-31',
				is_update: false,
				added_ids: ['b1', 'b2'],
				updated_ids: [],
				removed_ids: [],
				unchanged_ids: [],
				blocks: [
					{
						id: 'b1',
						title: 'DWH Architecture & OLAP',
						sources: 'dwh Ch.1–2 · Ex 1',
						priority: 'high',
						notes: 'Focus on **star vs. snowflake** trade-offs.',
						objectives: ['Compare OLTP and OLAP', 'Design a star schema'],
						optional: false,
						depends_on: []
					},
					{
						id: 'b2',
						title: 'ETL Pipelines',
						sources: 'dwh Ch.3',
						priority: 'medium',
						objectives: ['Explain extract, transform, and load stages'],
						optional: true,
						depends_on: ['b1']
					}
				]
			}
		},
		{
			kind: 'assistant',
			entry_id: 'a-proposal-note',
			stop_reason: 'stop',
			parts: [
				{
					type: 'text',
					text: 'I drafted a syllabus for Data Warehousing. Review it and click Apply to start tracking it.'
				}
			]
		}
	];
	await appendEntries(chatId, proposalCall);

	// Chat proposal card renders and Apply saves the syllabus.
	await page.goto(`/session/${chatId}`);
	const card = page.getByTestId('syllabus-proposal-card');
	await expect(card).toHaveAttribute('data-state', 'open');
	await expect(card.getByTestId('syllabus-proposal-folder')).toHaveText('Data Warehousing');
	await expect(card.getByTestId('syllabus-proposal-block')).toHaveCount(2);
	await page.screenshot({ path: test.info().outputPath('proposal.png'), animations: 'disabled' });
	await card.getByRole('button', { name: 'Apply', exact: true }).click();
	await expect(card).toHaveAttribute('data-state', 'decided');
	await expect(card.getByTestId('syllabus-proposal-outcome')).toHaveText('Applied');

	// Prepare a folder with a markdown file to attach from the Folder View right panel.
	await writeFile(
		resolve(projectFolder, 'syllabus-notes.md'),
		'# DWH Notes\n\nStar schema basics.\n'
	);

	// Sidebar shows the syllabus button once applied; clicking it opens Folder View.
	await expect(page.getByTestId(`sidebar-folder-syllabus-${folder.id}`)).toBeVisible();
	await page.getByTestId(`sidebar-folder-syllabus-${folder.id}`).click();
	await expect(page).toHaveURL(new RegExp(`/folder/${folder.id}/syllabus$`));
	await expect(page.getByTestId('syllabus-route-title')).toHaveText('Data Warehousing');
	await expect(page.getByTestId(`sidebar-folder-syllabus-${folder.id}`)).toHaveAttribute(
		'aria-current',
		'page'
	);
	await expect(page.getByTestId('syllabus-title')).toHaveText('Data Warehousing Exam Prep');
	await expect(page.getByTestId('syllabus-progress')).toContainText('0 of 1 core blocks done');
	await expect(page.getByTestId('syllabus-dag-node-b1')).toBeVisible();
	await expect(page.getByTestId('syllabus-dag-node-b2')).toHaveAttribute('data-optional', 'true');
	await expect(page.getByTestId('block-detail-title')).toHaveText('DWH Architecture & OLAP');
	await page.getByTestId('block-edit-button').click();
	const editor = page.getByTestId('block-editor-dialog');
	const priority = editor.getByRole('combobox', { name: 'Priority' });
	await expect(priority).toHaveText('High');
	await priority.click();
	await page.getByRole('option', { name: 'Low' }).click();
	await expect(priority).toHaveText('Low');
	await editor.getByRole('button', { name: 'Cancel' }).click();

	// Link an external concept via the concept picker.
	await page.getByTestId('block-link-concept').click();
	await page.getByTestId('concept-picker-show-all').click();
	await page.getByTestId('concept-picker-option-n_star').click();
	await page
		.getByTestId('concept-picker-dialog')
		.getByRole('button', { name: 'Done', exact: true })
		.click();
	await expect(page.getByTestId('block-concept-item-n_star')).toBeVisible();
	await expect(page.getByTestId('block-concept-source-n_star')).toHaveText('Manual');

	// Toggle Problem-first (exam prep) teaching style from the syllabus header.
	const styleToggle = page.getByTestId('syllabus-teaching-style-toggle');
	await expect(styleToggle).toHaveAttribute('data-style', 'first_principles');
	await expect(styleToggle).toContainText('First principles');
	await styleToggle.click();
	await expect(styleToggle).toHaveAttribute('data-style', 'problem_first');
	await expect(styleToggle).toHaveAttribute('aria-pressed', 'true');
	await expect(styleToggle).toContainText('Problem-first');

	// Run on-demand AI coverage check.
	await page.getByTestId('syllabus-check-coverage').click();
	await expect(page.getByTestId('block-coverage-summary')).toContainText('star schema modeling');
	await expect(page.getByTestId('objective-learn-this')).toBeVisible();
	await page.screenshot({ path: test.info().outputPath('desktop.png'), animations: 'disabled' });

	// Open the right panel on desktop: Files and Notes tabs are scoped to the folder.
	await page.getByRole('button', { name: 'Toggle right panel' }).click();
	const rightPanel = page.getByRole('tablist', { name: 'Right panel' });
	await expect(rightPanel.getByRole('tab', { name: 'Files', exact: true })).toBeVisible();
	await expect(rightPanel.getByRole('tab', { name: 'Notes', exact: true })).toBeVisible();
	await expect(rightPanel.getByRole('tab', { name: 'Plan', exact: true })).toHaveCount(0);
	await expect(page.getByTestId('files-empty')).toContainText('beside your syllabus');
	await page.getByTestId('files-empty').getByRole('button', { name: 'Attach folder' }).click();
	await fileTreeRow(page, 'syllabus-notes.md').click();
	await expect(page.getByTestId('markdown-viewer')).toContainText('Star schema basics.');
	await page.screenshot({
		path: test.info().outputPath('folder-files.png'),
		animations: 'disabled'
	});
	await rightPanel.getByRole('tab', { name: 'Notes', exact: true }).click();
	await expect(page.getByTestId('notes-panel')).toBeVisible();
	await expect(page.getByTestId('notes-tree')).toContainText('Folder files');
	await page.screenshot({
		path: test.info().outputPath('folder-notes.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Toggle right panel' }).click();

	// Change an input so Learn this must refresh the existing assessment.
	await page.getByTestId('block-unlink-concept-n_star').click();
	await expect(page.getByTestId('syllabus-coverage-stale')).toBeVisible();
	const launchResponse = page.waitForResponse(
		(response) =>
			response.request().method() === 'POST' && response.url().endsWith('/blocks/b1/launch')
	);
	await page.getByTestId('objective-learn-this').click();
	const launch = await launchResponse;
	expect(launch.ok()).toBe(true);
	expect(launch.request().postDataJSON()).toEqual({
		kind: 'teach',
		objective: 'Design a star schema'
	});
	const { session_id: sessionId, coverage_warning: warning } =
		(await launch.json()) as SyllabusLaunchResult;
	expect(warning).toBeTruthy();
	await expect(page).toHaveURL(new RegExp(`/session/${sessionId}$`));
	const opening = page.getByText("Let's learn the objective 'Design a star schema' from");
	await expect(opening).toHaveCount(1);
	await expect(page.getByText('star schema together')).toBeVisible();
	const notice = page.getByTestId('session-folder-notice');
	await expect(notice).toContainText(warning!);
	await page.screenshot({
		path: test.info().outputPath('coverage-warning.png'),
		animations: 'disabled'
	});
	await notice.getByRole('button', { name: 'Dismiss' }).click();
	await expect(notice).toBeHidden();

	await page.getByTestId(`sidebar-folder-syllabus-${folder.id}`).click();
	await page.getByTestId(`block-session-link-${sessionId}`).click();
	await expect(page).toHaveURL(new RegExp(`/session/${sessionId}$`));
	await expect(page.getByText('star schema together')).toBeVisible();
	await expect(opening).toHaveCount(1);
	await expect(notice).toBeHidden();

	await page.getByTestId(`sidebar-folder-syllabus-${folder.id}`).click();
	await page.getByTestId('syllabus-check-coverage').click();
	await expect(page.getByTestId('block-coverage-summary')).toContainText(
		'Coverage refreshed after the lesson started.'
	);
	await expect(page.getByTestId('syllabus-coverage-stale')).toBeHidden();

	// Marking the block done extracts the lesson's new teaching, then rates the block again by itself.
	await appendEntries(sessionId, [
		{
			kind: 'assistant',
			entry_id: 'a-star-lesson',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'A star schema joins one fact table to its dimensions.' }]
		}
	]);
	await page.getByTestId('block-status-trigger').click();
	await page.getByTestId('block-status-done').click();
	const summary = page.getByTestId('block-coverage-summary');
	await expect(summary).toContainText('Refreshed after you marked the block done.');
	await expect(summary.getByText('Covered', { exact: true })).toBeVisible();
	await expect(page.getByText('Star schema layout', { exact: true })).toBeVisible();
	// The new concept is course evidence, so the block that was not reassessed is now outdated.
	await expect(page.getByTestId('syllabus-coverage-stale')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('done-refreshed.png'),
		animations: 'disabled'
	});

	// Phone width defaults to List view and reflects done status.
	await page.setViewportSize({ width: 390, height: 844 });
	await page.goto(`/folder/${folder.id}/syllabus`);
	await expect(page.getByTestId('syllabus-list')).toBeVisible();
	await expect(page.getByTestId('block-status-trigger')).toHaveAttribute('data-status', 'done');
	await page.screenshot({ path: test.info().outputPath('phone.png'), animations: 'disabled' });
});
