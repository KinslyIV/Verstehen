import { test, expect } from '../fixtures';
import { scriptExtractors, waitForLayout } from '../graph';

test.use({ script: 'verify/scripts/chat-graph-proposal.json' });

for (const client of ['sidecar', 'remote'] as const) {
	test.describe(client, () => {
		test.use({ client });
		test('chat-graph-proposal', async ({
			page,
			request,
			seedGraph,
			serverAdmin,
			baseURL,
			playwright
		}) => {
			if (client === 'remote') {
				await page.goto('/');
				const pairing = await page.request.post('/api/auth/pairing-code', {
					headers: { authorization: `Bearer ${serverAdmin.token}` }
				});
				const { code } = await pairing.json();
				await page.getByLabel('Server address').fill(new URL(baseURL!).host);
				await page.getByLabel('Pairing code').fill(code);
				await page.getByRole('button', { name: 'Pair', exact: true }).click();
				await expect(page.getByRole('heading', { name: 'New session' })).toBeVisible();
			}
			const graphRequest =
				client === 'remote'
					? await playwright.request.newContext({
							baseURL,
							extraHTTPHeaders: { authorization: `Bearer ${serverAdmin.token}` }
						})
					: request;
			try {
				await seedGraph({
					nodes: [
						{ id: 'n_keep', name: 'Heat', statement: 'Heat transfers energy.', session: 'lesson' },
						{
							id: 'n_dup',
							name: 'Heat duplicate',
							statement: 'Heating moves energy.',
							session: 'notes'
						},
						{
							id: 'n_edit',
							name: 'Balance',
							statement: 'Energy has a balance.',
							session: 'lesson'
						},
						{ id: 'n_remove', name: 'Obsolete', statement: 'Old example.', session: 'lesson' }
					],
					chains: [
						{ id: 'arg_merge', premises: ['n_keep'], conclusion: 'n_dup', session: 'lesson' },
						{ id: 'arg_delete', premises: ['n_remove'], conclusion: 'n_edit', session: 'lesson' }
					]
				});
				await page.goto('/session/new?mode=chat');
				await page
					.getByRole('textbox', { name: 'What do you want to learn?' })
					.fill('Help me review my graph.');
				await page.keyboard.press('Enter');
				await expect(page.getByText('I can help you review your graph.')).toBeVisible();
				await scriptExtractors(graphRequest);
				await page
					.getByRole('textbox', { name: 'What do you want to learn?' })
					.fill('Please make these graph changes.');
				await page.keyboard.press('Enter');
				await expect(
					page.getByText('Review the graph changes above. Nothing changes until you apply them.')
				).toBeVisible();
				const chatPath = new URL(page.url()).pathname;
				const card = page.getByTestId('graph-proposal-card');
				await expect(card).toHaveAttribute('data-state', 'open');
				await expect(card.getByRole('checkbox')).toHaveCount(5);
				await expect(card.getByText('This cannot be undone.')).toHaveCount(2);
				await expect(card.getByText('Chains removed:')).toHaveCount(2);
				const idea = card.getByRole('checkbox', { name: 'Add idea · Conservation' });
				await idea.uncheck();
				await expect(card.getByRole('checkbox', { name: 'Add chain', exact: true })).toBeDisabled();
				await idea.check();
				await page.setViewportSize({ width: 360, height: 1800 });
				expect(
					await card.evaluate(
						(element) => element.scrollWidth <= element.clientWidth && element.clientWidth <= 360
					)
				).toBe(true);
				await card.screenshot({
					path: test.info().outputPath('graph-proposal-phone.png'),
					animations: 'disabled'
				});
				await page.setViewportSize({ width: 1280, height: 1500 });
				await card.getByRole('button', { name: 'Apply', exact: true }).click();
				await expect(card).toHaveAttribute('data-state', 'decided');
				await expect(card.getByTestId('graph-proposal-outcome')).toHaveText([
					'Applied',
					'Applied',
					'Applied',
					'Applied',
					'Applied'
				]);
				await page.reload();
				await expect(card).toHaveAttribute('data-state', 'decided');
				await card.screenshot({
					path: test.info().outputPath('graph-proposal-applied.png'),
					animations: 'disabled'
				});
				const graph = await (await graphRequest.get('/api/graph')).json();
				expect(graph.propositions.map((n: { name: string }) => n.name).sort()).toEqual([
					'Conservation',
					'Energy balance',
					'Heat'
				]);
				expect(graph.propositions.find((n: { id: string }) => n.id === 'n_keep').aliases).toContain(
					'Heating moves energy.'
				);
				expect(graph.chains).toHaveLength(1);
				expect(graph.chains[0].provenance[0].session_id).toBe(chatPath.split('/').at(-1));
				await page.goto('/graph');
				await expect(page.getByTestId('graph-canvas')).toBeVisible();
				await waitForLayout(graphRequest, 3);
				await page.screenshot({
					path: test.info().outputPath('graph-after-apply.png'),
					animations: 'disabled'
				});
			} finally {
				if (graphRequest !== request) await graphRequest.dispose();
			}
		});
	});
}
