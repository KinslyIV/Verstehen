import { test, expect } from '../fixtures';
import { demoGraph, setGraphSettings } from '../graph';

test.use({ script: 'none' });

test('graph-rendering-off', async ({ page, request, seedGraph, projectFolder }) => {
	const seed = await demoGraph(request);
	const code = await page.request.post('/api/code/sessions', { data: { folder: projectFolder } });
	expect(code.status(), await code.text()).toBe(200);
	const codeSession: string = (await code.json()).id;
	seed.nodes.push(
		{
			id: 'n_e1',
			name: 'Generators',
			statement: 'A generator yields values lazily.',
			session: codeSession
		},
		{
			id: 'n_e2',
			name: 'Iterators',
			statement: 'An iterator hands out one value at a time.',
			session: codeSession
		}
	);
	seed.chains.push({
		id: 'arg_ch10',
		premises: ['n_e1'],
		conclusion: 'n_e2',
		session: codeSession
	});
	await seedGraph(seed);
	await setGraphSettings(request, { rendering: false });
	await page.goto('/graph');
	const summary = page.getByTestId('knowledge-summary');
	await expect(summary).toContainText('19 propositions');
	await expect(summary).toContainText('10 chains');
	await expect(summary).toContainText('3 teaching sessions');
	await expect(summary).toContainText('1 code session');
	await expect(summary).toContainText('1 imported note');
	await expect(page.getByTestId('graph-canvas')).toHaveCount(0);
	await expect(page.getByRole('textbox', { name: 'Search nodes' })).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Graph display settings' })).toHaveCount(0);
	await expect(page.getByTestId('import-notes')).toBeVisible();
	await page.getByTestId('open-chain-table').click();
	await expect(page.getByTestId('chain-table')).toContainText('14 chains · 19 nodes');
	await page.screenshot({ path: test.info().outputPath('summary.png'), animations: 'disabled' });

	await page.keyboard.press('Escape');
	await expect(page.getByTestId('chain-table')).toBeHidden();

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	const dialog = page.getByTestId('settings-dialog');
	await expect(dialog).toBeVisible();
	await dialog.getByRole('button', { name: 'Graph', exact: true }).click();
	const renderingSwitch = dialog.getByRole('switch', { name: 'graph rendering enabled' });
	await expect(renderingSwitch).not.toBeChecked();
	const enabledSaved = page.waitForResponse(
		(response) =>
			response.url().endsWith('/api/settings') && response.request().method() === 'PATCH'
	);
	await renderingSwitch.click();
	await enabledSaved;
	await expect(renderingSwitch).toBeChecked();
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(page.getByTestId('graph-canvas')).toBeVisible();
	await expect(summary).toHaveCount(0);
	await expect
		.poll(async () => {
			const snapshot = await (await request.get('/api/graph')).json();
			const nodeIds: string[] = snapshot.nodes.map((node: { id: string }) => node.id);
			const positions = snapshot.positions as Record<string, { x: number; y: number }>;
			const nodeCoords = nodeIds.map((id) => positions[id]).filter(Boolean);
			const nonOrigin = nodeCoords.filter((pos) => pos.x !== 0 || pos.y !== 0).length;
			const distinct = new Set(nodeCoords.map((pos) => `${Math.round(pos.x)},${Math.round(pos.y)}`))
				.size;
			return (
				nodeCoords.length === nodeIds.length &&
				nonOrigin >= nodeIds.length - 1 &&
				distinct === nodeIds.length
			);
		})
		.toBe(true);

	await page.getByRole('link', { name: 'Settings', exact: true }).click();
	await expect(dialog).toBeVisible();
	await dialog.getByRole('button', { name: 'Graph', exact: true }).click();
	const disabledSaved = page.waitForResponse(
		(response) =>
			response.url().endsWith('/api/settings') && response.request().method() === 'PATCH'
	);
	await dialog.getByRole('switch', { name: 'graph rendering enabled' }).click();
	await disabledSaved;
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(summary).toBeVisible();
	await expect(page.getByTestId('graph-canvas')).toHaveCount(0);
});
