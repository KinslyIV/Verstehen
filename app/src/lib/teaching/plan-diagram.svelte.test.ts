import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import PlanDiagram from './plan-diagram.svelte';
import type { NodeStatus, Plan } from './plan.js';

const plan: Plan = {
	nodes: [
		{ id: 'a', title: 'Alpha' },
		{ id: 'b', title: 'Beta' }
	],
	edges: [{ from: 'a', to: 'b' }]
};
const statuses = new Map<string, NodeStatus>([
	['a', 'current'],
	['b', 'upcoming']
]);

async function renderLive(onfollow = vi.fn()) {
	const screen = await render(PlanDiagram, { plan, statuses, linked: new Set(['a']), onfollow });
	Object.assign(screen.container.style, {
		display: 'flex',
		flexDirection: 'column',
		width: '600px',
		height: '400px'
	});
	return { screen, onfollow };
}

test('a_linked_plan_node_follows_on_click_and_from_the_keyboard', async () => {
	const { onfollow } = await renderLive();
	const link = page.getByRole('button', { name: 'Alpha: Go to teaching step' });
	await link.click();
	expect(onfollow).toHaveBeenCalledWith('a');
	(link.element() as SVGGElement).focus();
	await userEvent.keyboard('{Enter}');
	await userEvent.keyboard(' ');
	expect(onfollow).toHaveBeenCalledTimes(3);
	expect(page.getByRole('button', { name: /Beta/ }).query()).toBeNull();
	expect(page.getByRole('group', { name: 'Plan diagram' }).query()).not.toBeNull();
});

test('a_plan_without_links_stays_an_image', async () => {
	await render(PlanDiagram, { plan, statuses });
	expect(page.getByRole('img', { name: 'Plan diagram' }).query()).not.toBeNull();
	expect(page.getByRole('button', { name: /Go to teaching step/ }).query()).toBeNull();
});

test('dragging_from_a_linked_node_pans_without_following', async () => {
	const { onfollow } = await renderLive();
	await page.getByRole('button', { name: 'Zoom in' }).click();
	const view = page.getByTestId('plan-view').element() as HTMLElement;
	const zoomed = view.style.transform;
	const link = page.getByRole('button', { name: 'Alpha: Go to teaching step' }).element();
	const rect = link.querySelector('rect')!;
	Object.assign(link, { setPointerCapture() {} });
	const fire = (type: string, x: number, detail = 0) => {
		const init = { bubbles: true, cancelable: true, button: 0, clientX: x, clientY: 10, detail };
		rect.dispatchEvent(
			type === 'click'
				? new MouseEvent(type, init)
				: new PointerEvent(type, { ...init, pointerId: 7 })
		);
	};
	fire('pointerdown', 10);
	fire('pointermove', 40);
	fire('pointerup', 40);
	fire('click', 40, 1);
	await expect.poll(() => view.style.transform).not.toBe(zoomed);
	expect(onfollow).not.toHaveBeenCalled();
	fire('pointerdown', 40);
	fire('pointerup', 40);
	fire('click', 40, 1);
	expect(onfollow).toHaveBeenCalledWith('a');
});

test('expand_opens_the_live_plan_in_a_dialog_and_a_node_there_closes_it_and_follows', async () => {
	const { onfollow } = await renderLive();
	await page.getByRole('button', { name: 'Expand plan' }).click();
	const expanded = page.getByTestId('plan-expanded');
	await expect.element(expanded).toBeVisible();
	expect(expanded.getByRole('button', { name: 'Expand plan' }).query()).toBeNull();
	await expanded.getByRole('button', { name: 'Alpha: Go to teaching step' }).click();
	expect(onfollow).toHaveBeenCalledWith('a');
	await expect.element(expanded).not.toBeInTheDocument();
	expect((page.getByTestId('zoom-dialog').element() as HTMLDialogElement).open).toBe(false);
});
