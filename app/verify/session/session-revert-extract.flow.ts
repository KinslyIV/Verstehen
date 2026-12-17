import { test, expect } from '../fixtures';
import { createSession } from '../compaction';
import { scriptExtractors } from '../graph';
import { openRevert } from '../revert';

test.use({ script: 'verify/scripts/session-revert-extract.json', expectedStatuses: [409] });

test('session-revert-extract', async ({ page, request, appendEntries }) => {
	await scriptExtractors(request);
	const id = await createSession(request, 'Slope of a curve');
	await appendEntries(id, [
		{ kind: 'user', entry_id: 'seed-learner', text: 'Teach me about rates' },
		{
			kind: 'assistant',
			entry_id: 'seed-teacher',
			stop_reason: 'stop',
			parts: [{ type: 'text', text: 'We compared the average rate of change between two points.' }]
		}
	]);
	await page.goto(`/session/${id}`);
	const shot = (name: string) =>
		page.screenshot({ path: test.info().outputPath(`${name}.png`), animations: 'disabled' });
	const entries = async () => (await (await request.get(`/api/sessions/${id}`)).json()).entries;
	const claims = async () =>
		(await (await request.get('/api/graph')).json()).propositions.map(
			(claim: { name: string }) => claim.name
		);
	const message = page.locator('[data-slot="message"]', { hasText: 'Teach me about rates' });

	// Uncovered teaching is named, and extracting it is off until the learner asks.
	const dialog = await openRevert(page, message);
	const extract = dialog.getByTestId('revert-extract');
	await expect(dialog).toContainText('1 tutor reply is not in your knowledge graph yet.');
	await expect(extract).not.toBeChecked();
	await shot('offer');

	// A failed extraction deletes nothing and stays open.
	await extract.check();
	const confirm = dialog.getByRole('button', { name: 'Revert', exact: true });
	await confirm.click();
	await expect(dialog.getByRole('status')).toContainText('Extracting knowledge');
	await shot('extracting');
	await expect(dialog.getByRole('alert')).toContainText('Nothing was deleted.', {
		timeout: 20_000
	});
	await expect(extract).toBeChecked();
	await shot('failed');
	expect(await entries()).toHaveLength(2);
	expect(await claims()).toEqual([]);

	// The retry saves the claim to the graph, then reverts.
	await confirm.click();
	await expect(dialog).toHaveCount(0, { timeout: 20_000 });
	await expect(page.getByRole('textbox', { name: 'What do you want to learn?' })).toHaveValue(
		'Teach me about rates'
	);
	await expect(message).toHaveCount(0);
	expect(await entries()).toEqual([]);
	expect(await claims()).toEqual(['Average rate']);
});
