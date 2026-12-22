import { beforeEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import SidebarFolderRow from './sidebar-folder-row.svelte';

const mockPage = vi.hoisted(() => ({
	route: { id: '/(lesson)/session/new' },
	params: {} as { id?: string }
}));
vi.mock('$app/state', () => ({ page: mockPage }));

const folder = {
	id: 'f1',
	name: 'Algorithms',
	parent_id: null,
	created_at: '2026-01-01T00:00:00Z'
};

function mount(
	overrides: Partial<{
		open: boolean;
		hasSyllabus: boolean;
		ontoggle: () => void;
	}> = {}
) {
	const ontoggle = overrides.ontoggle ?? vi.fn();
	render(SidebarFolderRow, {
		folder,
		depth: 0,
		open: overrides.open ?? false,
		dropActive: false,
		renaming: false,
		draggable: false,
		canDelete: true,
		hasSyllabus: overrides.hasSyllabus ?? false,
		ontoggle,
		onrename: async () => {},
		onrenamed: () => {},
		onstartrename: () => {},
		onnewsubfolder: () => {},
		onnewsession: () => {},
		onfiles: () => {},
		oninstructions: () => {},
		onsyllabus: () => {},
		ondelete: () => {},
		ondragitem: () => {}
	});
	return { ontoggle };
}

beforeEach(() => {
	mockPage.route.id = '/(lesson)/session/new';
	mockPage.params = {};
});

test('clicking_folder_name_toggles_expand_and_hides_syllabus_button_when_absent', async () => {
	const { ontoggle } = mount({ open: false });
	const button = page.getByTestId('sidebar-folder-f1');

	await expect.element(button).toHaveAttribute('aria-expanded', 'false');
	await button.click();
	expect(ontoggle).toHaveBeenCalledOnce();
	await expect.element(page.getByTestId('sidebar-folder-syllabus-f1')).not.toBeInTheDocument();
});

test('syllabus_button_opens_folder_view_and_marks_active_when_open', async () => {
	mockPage.route.id = '/(lesson)/folder/[id]/syllabus';
	mockPage.params = { id: 'f1' };
	mount({ open: true, hasSyllabus: true });

	const link = page.getByTestId('sidebar-folder-syllabus-f1');
	await expect.element(link).toBeVisible();
	await expect.element(link).toHaveAttribute('href', '/folder/f1/syllabus');
	await expect.element(link).toHaveAttribute('aria-current', 'page');
});

test('folder_ellipsis_opens_context_menu_alongside_syllabus_with_delete_last', async () => {
	mount({ open: false, hasSyllabus: true });

	await expect.element(page.getByTestId('sidebar-folder-syllabus-f1')).toBeVisible();
	await page.getByTestId('sidebar-folder-menu-f1').click();

	const menu = page.getByTestId('folder-context-menu');
	await expect.element(menu).toBeVisible();
	const items = menu.getByRole('menuitem').all();
	await expect.element(items.at(-1)!).toHaveTextContent('Delete');
});
