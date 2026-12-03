import { afterEach, expect, test, vi } from 'vitest';
import { StreamBuffer } from './stream-buffer.svelte';

let frames: FrameRequestCallback[] = [];
function stubFrames(reducedMotion = false) {
	frames = [];
	vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => frames.push(callback));
	vi.stubGlobal('cancelAnimationFrame', (id: number) => void (frames[id - 1] = () => {}));
	vi.stubGlobal('matchMedia', () => ({ matches: reducedMotion }));
}
function runFrame() {
	const callback = frames.shift()!;
	frames.length = 0;
	callback(0);
}
afterEach(() => vi.unstubAllGlobals());

test('stream_buffer_starts_at_the_initial_text_so_history_never_retypes', () => {
	stubFrames();
	const buffer = new StreamBuffer('Saved reply');
	buffer.update('Saved reply', true);
	expect(buffer.text).toBe('Saved reply');
	expect(frames).toHaveLength(0);
});

test('stream_buffer_reveals_new_text_frame_by_frame_and_stops_at_the_target', () => {
	stubFrames();
	const buffer = new StreamBuffer('');
	buffer.update('Hello world', true);
	expect(buffer.text).toBe('');
	const lengths: number[] = [];
	while (buffer.text !== 'Hello world') {
		runFrame();
		lengths.push(buffer.text.length);
	}
	expect(lengths[0]).toBeGreaterThan(0);
	expect(lengths.every((length, i) => i === 0 || length > lengths[i - 1])).toBe(true);
	expect(frames).toHaveLength(0);
});

test('stream_buffer_reveals_larger_backlogs_in_larger_steps', () => {
	stubFrames();
	const small = new StreamBuffer('');
	small.update('x'.repeat(10), true);
	runFrame();
	stubFrames();
	const large = new StreamBuffer('');
	large.update('x'.repeat(1000), true);
	runFrame();
	expect(large.text.length).toBeGreaterThan(small.text.length * 10);
});

test('stream_buffer_snaps_when_the_stream_ends', () => {
	stubFrames();
	const buffer = new StreamBuffer('');
	buffer.update('Partial', true);
	buffer.update('Partial and final', false);
	expect(buffer.text).toBe('Partial and final');
	frames.forEach((callback) => callback(0));
	expect(buffer.text).toBe('Partial and final');
});

test('stream_buffer_snaps_for_reduced_motion', () => {
	stubFrames(true);
	const buffer = new StreamBuffer('');
	buffer.update('No animation', true);
	expect(buffer.text).toBe('No animation');
	expect(frames).toHaveLength(0);
});

test('stream_buffer_snaps_when_the_text_is_replaced_instead_of_extended', () => {
	stubFrames();
	const buffer = new StreamBuffer('Old text');
	buffer.update('Different', true);
	expect(buffer.text).toBe('Different');
});

test('stream_buffer_destroy_cancels_the_pending_frame', () => {
	stubFrames();
	const buffer = new StreamBuffer('');
	buffer.update('Pending', true);
	buffer.destroy();
	frames.forEach((callback) => callback(0));
	expect(buffer.text).toBe('');
});

test('stream_buffer_never_splits_a_surrogate_pair', () => {
	stubFrames();
	const buffer = new StreamBuffer('');
	buffer.update('😀😀😀', true);
	runFrame();
	expect(buffer.text.length % 2).toBe(0);
});
