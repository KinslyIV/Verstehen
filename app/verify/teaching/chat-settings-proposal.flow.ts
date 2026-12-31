import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';

test.use({ pluginsEnabled: true, fakeNotePicker: 'temp' });

test.beforeEach(async ({ request, seedGraph }) => {
	await seedGraph({
		nodes: [],
		chains: [],
		folders: [{ id: 'f_physics', name: 'Physics' }]
	});
	const enabled = await request.put('/api/plugins/mcp-servers/enabled', {
		data: { enabled: true }
	});
	expect(enabled.ok()).toBe(true);
});

test.describe('settings and prompts', () => {
	test.use({ script: 'verify/scripts/chat-settings-proposal.json' });

	test('chat-settings-proposal', async ({ page, request }) => {
		const shot = (target: Page, name: string) =>
			target.screenshot({ path: test.info().outputPath(name), animations: 'disabled' });
		const visit = (url: string) => page.goto(url);

		await page.goto('/session/new?mode=chat');
		await page
			.getByRole('textbox', { name: 'What do you want to learn?' })
			.fill('I want to recall ideas myself, and skip web research.');
		await page.keyboard.press('Enter');
		await expect(page.getByText('Nothing changes until you apply them.')).toBeVisible();
		const chatPath = new URL(page.url()).pathname;

		const first = page.getByTestId('settings-proposal-card').first();
		await expect(first).toHaveAttribute('data-state', 'open');
		await expect(first.getByTestId('settings-proposal-change')).toHaveText([
			/Multiple choice → changes to Free recall/,
			/On → changes to Off/
		]);
		const research = first.getByRole('checkbox', { name: 'Tool · research' });
		await expect(first.getByRole('checkbox', { name: 'Quizzing' })).toBeChecked();
		await expect(research).toBeChecked();
		await research.uncheck();
		await shot(page, 'proposal-open.png');
		await first.getByRole('button', { name: 'Apply' }).click();

		const expectFirstOutcome = async () => {
			await expect(first).toHaveAttribute('data-state', 'decided');
			await expect(first.getByTestId('settings-proposal-outcome')).toHaveText([
				'Applied',
				'Dismissed'
			]);
			await expect(first.getByRole('button')).toHaveCount(0);
			await expect(first.getByRole('checkbox')).toHaveCount(0);
		};
		await expectFirstOutcome();
		await page.reload();
		await expectFirstOutcome();
		await shot(page, 'proposal-outcome-after-reload.png');

		const settings = await (await request.get('/api/settings')).json();
		expect(settings.quizzing).toBe('free');
		expect(settings.tools?.research ?? true).toBe(true);
		await visit('/settings?section=lesson');
		await expect(page.getByRole('button', { name: 'Free recall' })).toHaveAttribute(
			'aria-pressed',
			'true'
		);
		await shot(page, 'settings-applied.png');

		await visit('/settings?section=prompts');
		const sideChat = page.getByTestId('prompt-section-side-chat');
		await expect(sideChat.getByRole('group', { name: 'Base', exact: true })).toBeVisible();
		const style = sideChat.getByRole('group', { name: 'Style', exact: true });
		await style.getByRole('button', { name: '+ Add override' }).click();
		const styleEditor = page.getByRole('dialog', { name: 'Add override' });
		await expect(styleEditor.getByLabel('Override Markdown')).toHaveValue(
			/Compare alternatives in a table when their conditions matter/
		);
		await styleEditor.getByLabel('Override Markdown').fill('Give a worked example when helpful.');
		await styleEditor.getByRole('button', { name: 'Save and activate' }).click();
		await expect(style.getByText('Your version')).toBeVisible();
		await shot(page, 'side-chat-prompts.png');
		await style.getByRole('switch', { name: 'Use your override for Style' }).click();
		await expect(style.getByText('Default', { exact: true })).toBeVisible();

		const extraction = page.getByTestId('prompt-section-extraction');
		await expect(extraction.getByRole('group')).toHaveCount(2);
		await expect(extraction.getByRole('group', { name: 'Lessons', exact: true })).toBeVisible();
		const notes = extraction.getByRole('group', { name: 'Notes', exact: true });
		await notes.getByRole('button', { name: '+ Add override' }).click();
		const editor = page.getByRole('dialog', { name: 'Add override' });
		await editor.getByLabel('Override Markdown').fill('Extract the ideas in these notes.');
		await editor.getByRole('button', { name: 'Save and activate', exact: true }).click();
		await expect(notes.getByText('Your version')).toBeVisible();
		await shot(page, 'extraction-prompts.png');

		await visit(chatPath);
		await expectFirstOutcome();
	});
});

test.describe('server, symbol and folder', () => {
	test.use({ script: 'verify/scripts/chat-settings-proposal-cards.json' });

	test('chat-settings-proposal-cards', async ({ page, request }) => {
		await page.goto('/session/new?mode=chat');
		await page
			.getByRole('textbox', { name: 'What do you want to learn?' })
			.fill('Now tighten the checks and add the fixture server.');
		await page.keyboard.press('Enter');
		await expect(page.getByText('Review both before applying.')).toBeVisible();

		const second = page.getByTestId('settings-proposal-card').first();
		await expect(second.getByTestId('settings-proposal-warning')).toHaveText(
			'Applying runs this program on this computer and runs Test connection.'
		);
		await expect(second.getByTestId('settings-proposal-executable')).toHaveText(
			/\/backend\/\.venv\/bin\/python$/
		);
		await expect(second.getByTestId('settings-proposal-arg')).toHaveText(
			'../backend/tests/fixtures/mcp_servers.py'
		);
		await expect(second.getByTestId('settings-proposal-env')).toHaveText('FIXTURE_MODE=read only');
		await second.getByText(/Changes to the text in use/).click();
		const diff = second.getByTestId('settings-proposal-diff');
		await expect(diff.locator('[data-diff="added"]')).toHaveCount(2);
		await expect(diff.locator('[data-diff="removed"]')).toHaveCount(1);
		// Tall enough that the composer covers no part of the card.
		await page.setViewportSize({ width: 1280, height: 1600 });
		await second.screenshot({
			path: test.info().outputPath('prompt-diff-and-mcp-add.png'),
			animations: 'disabled'
		});

		await page.setViewportSize({ width: 360, height: 2000 });
		await expect(second).toBeVisible();
		expect(
			await second.evaluate(
				(card) => card.scrollWidth <= card.clientWidth && card.clientWidth <= 360
			)
		).toBe(true);
		await second.screenshot({
			path: test.info().outputPath('phone-proposal.png'),
			animations: 'disabled'
		});
		await page.setViewportSize({ width: 1280, height: 1600 });
		// Apply starts the server and tests its connection, so wait for the answer and not a fixed time.
		const applied = page.waitForResponse((response) => response.url().endsWith('/apply'));
		await second.getByRole('button', { name: 'Apply' }).click();
		expect((await applied).ok()).toBe(true);
		await expect(second.getByTestId('settings-proposal-outcome')).toHaveText([
			'Applied',
			'Applied'
		]);
		await expect(second.getByTestId('settings-proposal-warning')).toHaveCount(0);
		await second.screenshot({
			path: test.info().outputPath('prompt-and-mcp-applied.png'),
			animations: 'disabled'
		});
		const servers = await request.post('/api/plugins/mcp-servers/call/get_servers', { data: null });
		expect(JSON.stringify(await servers.json())).toContain('Local fixture');

		await page
			.getByRole('textbox', { name: 'What do you want to learn?' })
			.fill('Add entails (\\models) to my math symbols.');
		await page.keyboard.press('Enter');
		await expect(
			page.getByText('Apply this card to add entails to your math symbols.')
		).toBeVisible();
		const third = page.getByTestId('settings-proposal-card').nth(1);
		const symbolChange = third.getByTestId('settings-proposal-math-symbol');
		await expect(symbolChange).toContainText('entails');
		await expect(symbolChange).toContainText('\\models');
		await expect(symbolChange.locator('.katex')).toBeVisible();
		await third.screenshot({
			path: test.info().outputPath('math-symbol-proposal.png'),
			animations: 'disabled'
		});
		await third.getByRole('button', { name: 'Apply' }).click();
		await expect(third.getByTestId('settings-proposal-outcome')).toHaveText(['Applied']);
		const afterSymbol = await (await request.get('/api/settings')).json();
		expect(afterSymbol.math_symbols).toEqual([
			{ name: 'entails', latex: '\\models', aliases: ['semantic entailment', 'models'] }
		]);

		await page.getByRole('button', { name: 'Toggle right panel' }).click();
		await page.getByRole('tab', { name: 'Notes' }).click();
		await page.getByRole('button', { name: 'New', exact: true }).click();
		await page.getByRole('button', { name: 'Symbol', exact: true }).click();
		await page.keyboard.type('semantic entailment');
		await expect(
			page.getByTestId('math-picker').getByRole('option', { selected: true })
		).toContainText('\\models');

		await page.keyboard.press('Escape');
		await page.getByRole('button', { name: 'Toggle right panel' }).click();
		await page
			.getByRole('textbox', { name: 'What do you want to learn?' })
			.fill('Set Physics folder instructions to use SI units.');
		await page.keyboard.press('Enter');
		await expect(
			page.getByText('Apply this card to update the Physics folder instructions.')
		).toBeVisible();
		const fourth = page.getByTestId('settings-proposal-card').nth(2);
		await expect(fourth.getByText('Set folder instructions: Physics')).toBeVisible();
		await fourth.getByText('Changes to folder instructions (+2 −0 lines)').click();
		await expect(
			fourth.getByTestId('settings-proposal-diff').locator('[data-diff="added"]')
		).toHaveCount(2);
		await fourth.screenshot({
			path: test.info().outputPath('folder-instructions-proposal.png'),
			animations: 'disabled'
		});
		await fourth.getByRole('button', { name: 'Apply' }).click();
		await expect(fourth.getByTestId('settings-proposal-outcome')).toHaveText(['Applied']);

		await page.getByTestId('sidebar-folder-f_physics').click({ button: 'right' });
		await page.getByRole('menuitem', { name: 'Instructions…' }).click();
		const folderDialog = page.getByTestId('folder-instructions-dialog');
		await expect(folderDialog.getByTestId('folder-instructions-text')).toHaveValue(
			'Use SI units throughout.\nShow dimensional analysis.'
		);
		await folderDialog.getByRole('button', { name: 'Cancel' }).click();
	});
});
