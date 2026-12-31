import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { page } from 'vitest/browser';
import { tick } from 'svelte';
import ToolCallCard from '#lib/teaching/tool-call-card.svelte';
import { plugins } from './plugins.svelte.js';
import { PluginRuntime } from './runtime.svelte.js';
import type { ToolRenderer } from './types.js';

function setup() {
	const runtime = new PluginRuntime({
		id: 'example',
		name: 'Example',
		status: 'active',
		enabled: true,
		core: false
	});
	plugins.runtimes.set('example', runtime);
	return runtime;
}

afterEach(() => {
	plugins.runtimes.delete('example');
	vi.restoreAllMocks();
});

const props = {
	name: 'lookup',
	args: { key: 'word' },
	stopped: false,
	result: {
		kind: 'tool_result' as const,
		tool_call_id: '1',
		tool_name: 'lookup',
		text: 'found',
		details: { revision: 1 },
		is_error: false
	}
};
test('completed_tool_cards_keep_their_mount_during_unrelated_updates_and_abort_on_disable', async () => {
	const runtime = setup();
	const mount = vi.fn<ToolRenderer['mount']>((container, tool) => {
		container.textContent = tool.result?.text ?? '';
	});
	runtime.registerToolRenderer({ toolName: 'lookup', mount });
	const view = await render(ToolCallCard, props);
	await expect.element(page.getByTestId('plugin-tool-card')).toHaveTextContent('found');
	await view.rerender(structuredClone(props));
	await tick();
	expect(mount).toHaveBeenCalledOnce();
	const tool = mount.mock.calls[0]![1];
	expect(tool.result?.details).toEqual({ revision: 1 });
	await view.rerender({ ...props, result: { ...props.result, details: { revision: 2 } } });
	await tick();
	expect(mount).toHaveBeenCalledTimes(2);
	expect(tool.signal.aborted).toBe(true);
	const updated = mount.mock.calls[1]![1];
	expect(updated.result?.details).toEqual({ revision: 2 });
	expect(updated.signal.aborted).toBe(false);
	runtime.retire();
	await expect.element(page.getByTestId('tool-call-card')).toBeVisible();
	expect(updated.signal.aborted).toBe(true);
});

test('a_failed_mount_falls_back_and_a_fresh_registration_can_retry_the_same_renderer', async () => {
	vi.spyOn(console, 'error').mockImplementation(() => {});
	const runtime = setup();
	const mount = vi
		.fn<ToolRenderer['mount']>()
		.mockImplementationOnce(() => {
			throw new Error('broken');
		})
		.mockImplementation((container) => {
			container.textContent = 'Recovered';
		});
	const renderer = { toolName: 'lookup', mount };
	const remove = runtime.registerToolRenderer(renderer);
	await render(ToolCallCard, props);
	await expect.element(page.getByTestId('tool-call-card')).toBeVisible();
	remove();
	runtime.registerToolRenderer(renderer);
	await expect.element(page.getByTestId('plugin-tool-card')).toHaveTextContent('Recovered');
});

test('a_renderer_is_told_the_session_the_call_and_whether_it_arrived_while_the_card_was_watched', async () => {
	const runtime = setup();
	const mount = vi.fn<ToolRenderer['mount']>();
	runtime.registerToolRenderer({ toolName: 'lookup', mount });
	const view = await render(ToolCallCard, {
		...props,
		result: undefined,
		sessionId: 's1',
		toolCallId: 'c1'
	});
	await view.rerender({ ...props, sessionId: 's1', toolCallId: 'c1' });
	await tick();
	expect(mount.mock.calls.at(-1)![1]).toMatchObject({
		sessionId: 's1',
		toolCallId: 'c1',
		arrived: true
	});
	view.unmount();
	await render(ToolCallCard, { ...props, sessionId: 's1', toolCallId: 'c1' });
	await tick();
	expect(mount.mock.calls.at(-1)![1]).toMatchObject({ arrived: false });
});
