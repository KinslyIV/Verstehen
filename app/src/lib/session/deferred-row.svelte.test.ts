import { expect, test } from 'vitest';
import '../../routes/layout.css';
import { render } from 'vitest-browser-svelte';
import Host from './fixtures/deferred-row-host.svelte';

async function paintedFrames(count: number) {
	for (let i = 0; i < count; i++) await new Promise(requestAnimationFrame);
}

test('a_long_reply_keeps_its_height_and_the_scroll_position_when_it_stops_being_among_the_newest', async () => {
	const screen = await render(Host, { eager: true });
	const viewport = screen.getByLabelText('Conversation').element();
	const reply = screen.getByTestId('long-reply').element() as HTMLElement;
	await expect.poll(() => reply.offsetHeight).toBe(3000);
	viewport.scrollTop = viewport.scrollHeight;
	await paintedFrames(4);
	const before = viewport.scrollTop;
	await screen.rerender({ eager: false });
	await paintedFrames(4);
	expect(getComputedStyle(reply).contentVisibility).toBe('auto');
	expect(reply.offsetHeight).toBe(3000);
	expect(viewport.scrollTop).toBe(before);
});

/** An inherited colour swaps a code block's thin scrollbar for a taller one, which moves the view. */
test('following_a_reply_does_not_restyle_the_scrollbars_inside_messages', async () => {
	const screen = await render(Host, { eager: true });
	const viewport = screen.getByLabelText('Conversation').element();
	const reply = screen.getByTestId('long-reply').element();
	viewport.toggleAttribute('data-autoscrolling', true);
	expect(getComputedStyle(viewport).scrollbarColor).not.toBe('auto');
	expect(getComputedStyle(reply).scrollbarColor).toBe('auto');
});
