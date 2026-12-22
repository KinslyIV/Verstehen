import { test, expect } from '../fixtures';
import { createSession } from '../compaction';

test.use({ script: 'verify/scripts/health.json' });

test('sidebar-archive', async ({ page, request }) => {
	const algebra = await createSession(request, 'Algebra basics');
	const current = await createSession(request, 'Vectors and matrices');
	const organization = async () =>
		(await (await request.get('/api/graph/sources')).json()).organization;
	const created = await request.post('/api/graph/sources', {
		data: { action: 'create-folder', name: 'Inbox', parent_id: null }
	});
	const inboxId = (await created.json()).created_folder_id;
	await page.goto(`/session/${current}`);
	await page.getByTestId(`sidebar-folder-${inboxId}`).click();

	// Pin a session in a subfolder, then archive and restore it without changing its placement.
	await page.getByTestId(`sidebar-folder-menu-${inboxId}`).click();
	const folderMenuItems = page.getByTestId('folder-context-menu').getByRole('menuitem');
	await expect(folderMenuItems.last()).toHaveText('Delete');
	await page.getByRole('menuitem', { name: 'New subfolder' }).click();
	const input = page.getByTestId('source-name-input');
	await input.fill('Topics');
	await input.press('Enter');
	await expect(page.getByRole('button', { name: 'Topics', exact: true })).toBeVisible();
	const topics = (await organization()).folders.find(
		(folder: { name: string }) => folder.name === 'Topics'
	);
	await page
		.locator(`[data-source-drag-row="${algebra}"]`)
		.dragTo(page.getByTestId(`sidebar-folder-row-${topics.id}`));
	await expect
		.poll(async () => (await organization()).placements[algebra]?.folder_id)
		.toBe(topics.id);
	await page.getByTestId(`sidebar-folder-${topics.id}`).click();

	const algebraTreeRow = page.locator(`[data-sidebar-row-key="tree:${algebra}"]`);
	await expect(algebraTreeRow).toBeVisible();
	await algebraTreeRow.hover();
	await algebraTreeRow.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Pin', exact: true }).click();

	const pinnedSection = page.getByTestId('sidebar-pinned');
	await expect(pinnedSection).toBeVisible();
	await expect(pinnedSection.locator(`[data-sidebar-row-key="pinned:${algebra}"]`)).toBeVisible();
	await expect(algebraTreeRow).toBeVisible();
	await page.reload();
	await expect(pinnedSection.locator(`[data-sidebar-row-key="pinned:${algebra}"]`)).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('nested-pinned-sidebar.png'),
		animations: 'disabled'
	});

	// Search hides Pinned shortcuts so there are no duplicates, and Clear restores them.
	const search = page.getByTestId('session-search');
	await search.fill('Algebra');
	await expect(pinnedSection).toHaveCount(0);
	await expect(algebraTreeRow).toBeVisible();
	await page.getByTestId('session-search-clear').click();
	await expect(search).toHaveValue('');
	await expect(pinnedSection).toBeVisible();

	const pin = pinnedSection.getByTestId(`sidebar-row-pinned:${algebra}`);
	await pin.hover();
	await pin.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Archive on this device' }).click();
	await expect(algebraTreeRow).toHaveCount(0);
	await expect(pinnedSection).toHaveCount(0);
	await page.reload();
	const archive = page.getByTestId('sidebar-archive');
	await expect(archive.getByRole('button', { name: 'Archived 1' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await search.fill('Algebra');
	const archived = archive.getByTestId(`sidebar-row-archive:${algebra}`);
	await expect(archived).toBeVisible();
	await expect(page.getByRole('link', { name: /Algebra basics/ })).toHaveCount(1);
	await page.screenshot({
		path: test.info().outputPath('archived-search.png'),
		animations: 'disabled'
	});
	await page.getByTestId('session-search-clear').click();
	await archive.getByRole('button', { name: 'Archived 1' }).click();
	await archived.hover();
	await archived.getByTestId('session-row-menu').click();
	await page.getByRole('menuitem', { name: 'Restore to sidebar' }).click();
	await expect(archive).toHaveCount(0);
	await expect(algebraTreeRow).toBeVisible();
	await expect(pin).toBeVisible();
	expect((await organization()).placements[algebra]?.folder_id).toBe(topics.id);
});
