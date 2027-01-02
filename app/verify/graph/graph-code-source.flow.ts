import { execFile } from 'node:child_process';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import { test, expect } from '../fixtures';
import { nodePoint, waitForLayout } from '../graph';

const retainProse = `
import asyncio
import sys
from pathlib import Path
from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.database import open_database
from verstehen.store.external_conversations import ConversationKey, ExternalConversationsStore, TranscriptMessage

async def main():
    async with open_database(Path(sys.argv[1]) / "verstehen.db") as database:
        store = ExternalConversationsStore(database)
        async with database.transaction() as connection:
            project_id = await CodeSessionsStore(database).bind_project(connection, "folder", sys.argv[3], sys.argv[2])
            conversation = await store.activate(connection, ConversationKey(agent="claude", conversation_id="stacks"), project_id)
            await store.save_messages(connection, conversation, [
                TranscriptMessage("intro", "agent", "Unrelated greeting."),
                TranscriptMessage("question", "learner", "Which item does a stack remove first?"),
                TranscriptMessage("answer", "agent", "A stack removes the most recently added item first."),
                TranscriptMessage("example", "agent", "Think of the top plate in a pile."),
            ])

asyncio.run(main())
`;

test.use({ script: 'verify/scripts/health.json' });

test('graph-code-source', async ({ page, projectFolder, dataDirectory, seedGraph }) => {
	const created = await page.request.post('/api/code/sessions', {
		data: { folder: projectFolder }
	});
	expect(created.ok()).toBe(true);
	const { id } = await created.json();
	await promisify(execFile)(
		resolve('../backend/.venv/bin/python'),
		['-c', retainProse, dataDirectory, id, projectFolder],
		{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
	);
	await seedGraph({
		nodes: [
			{
				id: 'n_stack',
				name: 'Stack',
				statement: 'A stack uses last-in, first-out ordering.',
				session: id,
				messageId: 'answer'
			}
		],
		chains: []
	});

	await page.goto('/graph');
	await expect(page.getByTestId('graph-canvas')).toBeVisible();
	await waitForLayout(page.request, 1);
	const point = await nodePoint(page, page.request, 'n_stack');
	await page.mouse.click(point.x, point.y);
	const card = page.getByTestId('node-card');
	await card.getByRole('button', { name: 'Code · project' }).click();
	const dialog = page.getByRole('dialog', { name: 'Conversation source' });
	await expect(dialog.getByText('Which item does a stack remove first?')).toBeVisible();
	await expect(dialog.getByText('Agent · Source message')).toBeVisible();
	await expect(
		dialog.getByText('A stack removes the most recently added item first.')
	).toBeVisible();
	await expect(dialog.getByText('Think of the top plate in a pile.')).toBeVisible();
	await expect(dialog.getByText('Unrelated greeting.')).toHaveCount(0);
	await expect(page).toHaveURL(/\/graph$/);
	await page.screenshot({ path: test.info().outputPath('conversation-source.png') });
	await page.keyboard.press('Escape');
	await expect(dialog).toBeHidden();
	await expect(card.getByRole('button', { name: 'Code · project' })).toBeFocused();
});
