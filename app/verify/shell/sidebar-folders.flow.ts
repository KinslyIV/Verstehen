import { test, expect } from '../fixtures';
import { createSession } from '../compaction';

test.use({ script: 'verify/scripts/health.json' });

interface Folder {
	id: string;
	name: string;
	parent_id: string | null;
}

test('sidebar-folders', async ({ page, request }) => {
	const algebra = await createSession(request, 'Algebra basics');
	const geometry = await createSession(request, 'Geometry proofs');
	const organization = async () =>
		(await (await request.get('/api/graph/sources')).json()).organization;
	const folderNamed = async (name: string): Promise<Folder> =>
		(await organization()).folders.find((folder: Folder) => folder.name === name);
	const dragRow = (id: string) => page.locator(`[data-source-drag-row="${id}"]`);
	const folderRow = (id: string) => page.getByTestId(`sidebar-folder-row-${id}`);
	const folderButton = (name: string) => page.getByRole('button', { name, exact: true });
	const folderMenu = (name: string) => folderButton(name).click({ button: 'right' });
	const algebraLink = page.getByRole('link', { name: /Algebra basics/ });
	const geometryLink = page.getByRole('link', { name: /Geometry proofs/ });
	const nameInput = page.getByTestId('source-name-input');
	const submitFolderName = async (name: string) => {
		await nameInput.fill(name);
		await nameInput.press('Enter');
		await expect(folderButton(name)).toBeVisible();
	};

	await page.goto('/session/new');
	await expect(algebraLink).toBeVisible();

	// Add folder: an inline row, then a closed folder row above the sessions.
	await page.getByTestId('sidebar-add-folder').click();
	await submitFolderName('Maths');
	const { id: mathsId } = await folderNamed('Maths');
	await expect(folderRow(mathsId)).toContainText('Maths');
	await expect(page.getByTestId(`sidebar-folder-${mathsId}`)).toHaveAttribute(
		'aria-expanded',
		'false'
	);

	// Drag a session in: it leaves the top level and shows once the folder opens.
	await dragRow(algebra).dragTo(folderRow(mathsId));
	await expect
		.poll(async () => (await organization()).placements[algebra]?.folder_id)
		.toBe(mathsId);
	await expect(algebraLink).toHaveCount(0);
	await page.getByTestId(`sidebar-folder-${mathsId}`).click();
	await expect(algebraLink).toBeVisible();
	await expect(geometryLink).toBeVisible();

	// Folders lead the list, and placement and open state survive a reload.
	await page.reload();
	await expect(algebraLink).toBeVisible();
	await expect(page.getByTestId(`sidebar-folder-${mathsId}`)).toHaveAttribute(
		'aria-expanded',
		'true'
	);
	const folderTop = (await page.getByTestId(`sidebar-folder-${mathsId}`).boundingBox())!.y;
	expect(folderTop).toBeLessThan((await geometryLink.boundingBox())!.y);
	await page.screenshot({
		path: test.info().outputPath('folder-open.png'),
		animations: 'disabled'
	});

	// Rename and New subfolder through the folder menu.
	await folderMenu('Maths');
	await page.getByRole('menuitem', { name: 'Rename' }).click();
	await submitFolderName('Mathematics');
	await expect(folderRow(mathsId)).toContainText('Mathematics');
	expect((await folderNamed('Mathematics')).id).toBe(mathsId);

	await folderMenu('Mathematics');
	await page.getByRole('menuitem', { name: 'New subfolder' }).click();
	await submitFolderName('Linear');
	const linear = await folderNamed('Linear');
	expect(linear.parent_id).toBe(mathsId);
	await expect(folderRow(linear.id)).toContainText('Linear');
	await page.screenshot({ path: test.info().outputPath('subfolder.png'), animations: 'disabled' });

	// Delete asks for confirmation while a session sits below the folder; Cancel keeps it.
	await dragRow(geometry).dragTo(folderRow(linear.id));
	await expect
		.poll(async () => (await organization()).placements[geometry]?.folder_id)
		.toBe(linear.id);
	await folderMenu('Mathematics');
	await page.getByRole('menuitem', { name: 'Delete' }).click();
	await expect(page.getByTestId('delete-folder-dialog')).toBeVisible();
	await expect(page.getByTestId('delete-traces-checkbox')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('delete-confirm-cancel.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Cancel', exact: true }).click();
	await expect(page.getByTestId('delete-folder-dialog')).toHaveCount(0);

	// A folder cannot drop into its own descendant; it can move out and back in.
	await dragRow(mathsId).dragTo(folderRow(linear.id));
	await page.waitForTimeout(300);
	expect((await folderNamed('Mathematics')).parent_id).toBeNull();
	await dragRow(linear.id).dragTo(page.getByTestId('sidebar-root-drop'));
	await expect.poll(async () => (await folderNamed('Linear')).parent_id).toBeNull();
	await dragRow(linear.id).dragTo(folderRow(mathsId));
	await expect.poll(async () => (await folderNamed('Linear')).parent_id).toBe(mathsId);

	// The Chains table shows the same folders.
	await page.goto('/graph');
	await page.getByTestId('open-chain-table').click();
	await expect(page.getByTestId(`folder-row-${mathsId}`)).toContainText('Mathematics');
	await page.getByTestId(`folder-toggle-${mathsId}`).click();
	await expect(page.getByTestId(`folder-row-${linear.id}`)).toContainText('Linear');
	await page.screenshot({ path: test.info().outputPath('chains.png'), animations: 'disabled' });
	await page.getByTestId('chain-table-close').click();

	// Moving the session out lets the emptied folder go.
	await page.goto('/session/new');
	await expect(geometryLink).toHaveCount(0);
	await page.getByTestId(`sidebar-folder-${linear.id}`).click();
	await expect(geometryLink).toBeVisible();
	await dragRow(geometry).dragTo(page.getByTestId('sidebar-root-drop'));
	await expect.poll(async () => (await organization()).placements[geometry]?.folder_id).toBeNull();
	await folderMenu('Linear');
	await page.getByRole('menuitem', { name: 'Delete' }).click();
	await expect(page.getByRole('button', { name: 'Linear', exact: true })).toHaveCount(0);
	await expect
		.poll(async () => (await organization()).folders.map((folder: Folder) => folder.name))
		.toEqual(['Mathematics']);
	await expect(geometryLink).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('after-delete.png'),
		animations: 'disabled'
	});

	// A parent and its empty child go together in one delete.
	await dragRow(algebra).dragTo(page.getByTestId('sidebar-root-drop'));
	await expect.poll(async () => (await organization()).placements[algebra]?.folder_id).toBeNull();
	await folderMenu('Mathematics');
	await page.getByRole('menuitem', { name: 'New subfolder' }).click();
	await submitFolderName('Pair');
	await expect(folderRow((await folderNamed('Pair')).id)).toBeVisible();
	await folderMenu('Mathematics');
	await page.getByRole('menuitem', { name: 'Delete' }).click();
	await expect(page.getByTestId('delete-folder-dialog')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('delete-folder-dialog.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Delete', exact: true }).click();
	await expect(page.getByRole('button', { name: 'Mathematics', exact: true })).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Pair', exact: true })).toHaveCount(0);
	await expect.poll(async () => (await organization()).folders).toEqual([]);
	await expect(geometryLink).toBeVisible();
});

test('sidebar folder menus move and start sessions', async ({ page, request }) => {
	const geometry = await createSession(request, 'Geometry proofs');
	const organization = async () =>
		(await (await request.get('/api/graph/sources')).json()).organization;
	const folderRow = (id: string) => page.getByTestId(`sidebar-folder-row-${id}`);
	const folderButton = (name: string) => page.getByRole('button', { name, exact: true });
	const folderMenu = (name: string) => folderButton(name).click({ button: 'right' });
	const geometryLink = page.getByRole('link', { name: /Geometry proofs/ });

	// Move to folder works from the session menu, with No folder to move back out.
	const inboxId = (
		await (
			await request.post('/api/graph/sources', {
				data: { action: 'create-folder', name: 'Inbox', parent_id: null }
			})
		).json()
	).created_folder_id;
	await page.goto('/session/new');
	await expect(folderRow(inboxId)).toBeVisible();
	await geometryLink.click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Move to folder' }).click();
	await page.screenshot({ path: test.info().outputPath('move-menu.png'), animations: 'disabled' });
	await page.getByRole('menuitem', { name: 'Inbox' }).click();
	await expect
		.poll(async () => (await organization()).placements[geometry]?.folder_id)
		.toBe(inboxId);
	await page.getByTestId(`sidebar-folder-${inboxId}`).click();
	await geometryLink.click({ button: 'right' });
	await page.getByRole('menuitem', { name: 'Move to folder' }).click();
	await page.getByRole('menuitem', { name: 'No folder' }).click();
	await expect.poll(async () => (await organization()).placements[geometry]?.folder_id).toBeNull();

	// New session here › Practice opens the practice page for the folder.
	await folderMenu('Inbox');
	await page.getByRole('menuitem', { name: 'New session here' }).click();
	await expect(page.getByTestId('folder-new-session-menu')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('folder-menu.png'),
		animations: 'disabled'
	});
	await page.getByRole('menuitem', { name: 'Practice', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/session/new\\?mode=practice&folder=${inboxId}$`));
	await expect(page.getByTestId('kind-practice')).toHaveAttribute('aria-current', 'page');

	// New teaching here creates the session inside the folder.
	await folderMenu('Inbox');
	await page.getByRole('menuitem', { name: 'New session here' }).click();
	await page.getByRole('menuitem', { name: 'Teaching', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/session/new\\?folder=${inboxId}$`));
	await page.getByRole('textbox', { name: 'What do you want to learn?' }).fill('Fresh topic');
	await page.getByRole('button', { name: 'Send', exact: true }).click();
	await expect(page).toHaveURL(/\/session\/(?!new)[^/?]+$/);
	const freshId = page.url().split('/').pop()!;
	await expect
		.poll(async () => (await organization()).placements[freshId]?.folder_id)
		.toBe(inboxId);
	await page.screenshot({ path: test.info().outputPath('new-here.png'), animations: 'disabled' });

	// Deleting a folder that holds a session asks for confirmation and removes both.
	await folderMenu('Inbox');
	await page.getByRole('menuitem', { name: 'Delete' }).click();
	await expect(page.getByTestId('delete-folder-dialog')).toBeVisible();
	await expect(page.getByTestId('delete-traces-checkbox')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('delete-folder-with-session.png'),
		animations: 'disabled'
	});
	await page.getByRole('button', { name: 'Delete', exact: true }).click();
	await expect(page.getByRole('button', { name: 'Inbox', exact: true })).toHaveCount(0);
	await expect.poll(async () => (await organization()).folders).toEqual([]);
	expect((await request.get(`/api/sessions/${freshId}`)).status()).toBe(404);
});
