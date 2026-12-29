import { expect, test } from 'vitest';
import '../../routes/layout.css';
import { render } from 'vitest-browser-svelte';
import Host from './fixtures/windowed-row-host.svelte';

async function paintedFrames(count: number) {
	for (let i = 0; i < count; i++) await new Promise(requestAnimationFrame);
}

test('a_long_reply_keeps_its_height_and_the_scroll_position_when_it_is_no_longer_kept_and_empties', async () => {
	const screen = await render(Host, { sent: false });
	const viewport = screen.getByLabelText('Conversation').element();
	const reply = screen.getByTestId('long-reply').element() as HTMLElement;
	await expect.poll(() => reply.offsetHeight).toBe(3000);
	viewport.scrollTop = viewport.scrollHeight;
	await paintedFrames(4);
	const before = viewport.scrollTop;
	await screen.rerender({ sent: true });
	await expect.poll(() => reply.hasAttribute('data-unmounted')).toBe(true);
	await paintedFrames(4);
	expect(reply.offsetHeight).toBe(3000);
	expect(viewport.scrollTop).toBe(before);
});
