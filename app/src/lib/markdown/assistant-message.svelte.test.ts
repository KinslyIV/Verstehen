import { afterEach, expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import AssistantMessage from './assistant-message.svelte';

afterEach(() => vi.unstubAllGlobals());

function stubFrames() {
	const frames: FrameRequestCallback[] = [];
	vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => frames.push(callback));
	vi.stubGlobal('cancelAnimationFrame', () => {});
	vi.stubGlobal('matchMedia', () => ({ matches: false }));
	return frames;
}

test('assistant_message_shows_existing_content_at_once_and_types_only_new_text', async () => {
	const frames = stubFrames();
	const screen = await render(AssistantMessage, { content: 'Saved reply', streaming: true });
	expect(document.querySelector('.markdown')?.textContent).toBe('Saved reply');
	await screen.rerender({ content: 'Saved reply and more' });
	await expect.poll(() => frames.length).toBe(1);
	expect(document.querySelector('.markdown')?.textContent?.length).toBeLessThan(20);
	frames.shift()!(33);
	await expect
		.poll(() => document.querySelector('.markdown')?.textContent?.length)
		.toBeGreaterThan('Saved reply'.length);
});

test('assistant_message_shows_the_full_text_when_streaming_stops', async () => {
	stubFrames();
	const screen = await render(AssistantMessage, { content: 'Start', streaming: true });
	await screen.rerender({ content: 'Start and finish', streaming: false });
	await expect
		.poll(() => document.querySelector('.markdown')?.textContent)
		.toBe('Start and finish');
});
