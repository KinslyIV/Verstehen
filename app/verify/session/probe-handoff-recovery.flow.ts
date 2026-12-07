import { createSession } from '../compaction';
import { test, expect } from '../fixtures';

test.use({ script: 'verify/scripts/probe-handoff-recovery.json' });

test('probe-handoff-recovery', async ({ page, request, appendEntries }) => {
	const id = await createSession(request, 'Secant slopes');
	await appendEntries(id, [
		{
			kind: 'assistant',
			stop_reason: 'stop',
			parts: [
				{
					type: 'tool_call',
					tool_call_id: 'assessment',
					tool_name: 'probe_done',
					arguments: {
						assessment: {
							strands: [{ strand: 'Slope', assessment: 'Understands two points.' }]
						}
					}
				}
			]
		},
		{
			kind: 'tool_result',
			is_error: false,
			tool_call_id: 'assessment',
			tool_name: 'probe_done',
			text: 'Assessment recorded.',
			details: { ok: true }
		}
	]);

	await page.goto(`/session/${id}`);
	await expect(page.getByTestId('phase-divider-plan')).toHaveCount(1);
	await expect(page.getByText('The model hit an output limit', { exact: false })).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('retryable-error.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Retry', exact: true }).click();
	await expect(page.getByText('We can use two points to find the slope.')).toBeVisible();
	await page.reload();
	await expect(page.getByTestId('phase-divider-plan')).toHaveCount(1);
	await expect(page.getByText('We can use two points to find the slope.')).toBeVisible();
	await page.screenshot({ path: test.info().outputPath('recovered.png'), animations: 'disabled' });
});
