import { test, expect } from '../fixtures';
import type { Entry } from '../../src/lib/api/client';

test.use({ script: 'verify/scripts/folder-syllabus.json' });

test('folder-syllabus', async ({ page, request, appendEntries, seedGraph }) => {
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

	// Sidebar shows the syllabus icon button once applied.
	await expect(page.getByTestId(`sidebar-folder-syllabus-${folder.id}`)).toBeVisible();

	// Open the Syllabus page and inspect the DAG + block detail panel.
	await card.getByTestId('syllabus-proposal-open').click();
	await expect(page).toHaveURL(new RegExp(`/folder/${folder.id}/syllabus$`));
	await expect(page.getByTestId('syllabus-title')).toHaveText('Data Warehousing Exam Prep');
	await expect(page.getByTestId('syllabus-progress')).toContainText('0 of 1 core blocks done');
	await expect(page.getByTestId('syllabus-dag-node-b1')).toBeVisible();
	await expect(page.getByTestId('syllabus-dag-node-b2')).toHaveAttribute('data-optional', 'true');
	await expect(page.getByTestId('block-detail-title')).toHaveText('DWH Architecture & OLAP');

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

	// Run on-demand AI coverage check.
	await page.getByTestId('syllabus-check-coverage').click();
	await expect(page.getByTestId('block-coverage-summary')).toContainText('star schema modeling');
	await expect(page.getByTestId('objective-learn-this')).toBeVisible();
	await page.screenshot({ path: test.info().outputPath('desktop.png'), animations: 'disabled' });

	// Launch a targeted lesson from the missing objective and confirm status flips to in_progress.
	await page.getByTestId('objective-learn-this').click();
	await expect(page).toHaveURL(/\/session\/(?!new)[^/]+$/);
	await expect(page.getByText('star schema together')).toBeVisible();

	// Phone width defaults to List view and reflects in_progress status.
	await page.setViewportSize({ width: 390, height: 844 });
	await page.goto(`/folder/${folder.id}/syllabus`);
	await expect(page.getByTestId('syllabus-list')).toBeVisible();
	await expect(page.getByTestId('block-status-in_progress')).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await page.screenshot({ path: test.info().outputPath('phone.png'), animations: 'disabled' });
});
