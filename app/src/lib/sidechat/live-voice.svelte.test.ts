import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { FakePeer, FakeSocket, installLiveFakes, settle } from './live-fakes.js';
import { LiveVoice } from './live-voice.svelte.js';

let saved: ReturnType<typeof vi.fn<() => Promise<void>>>;
let voice: LiveVoice;
const call = { segmentId: 'seg-1', shareWithTutor: false };

beforeEach(() => {
	saved = vi.fn(async () => {});
	voice = new LiveVoice('lesson one', saved);
});
let restore = () => {};
afterEach(() => {
	voice.dispose();
	vi.useRealTimers();
	restore();
});

async function goLive() {
	const fakes = installLiveFakes();
	restore = fakes.restore;
	await voice.start(call);
	await settle();
	const socket = FakeSocket.instances[0]!;
	socket.open();
	socket.receive({ type: 'answer', sdp: 'remote-answer' });
	await settle();
	FakePeer.instances[0]!.connect();
	return { ...fakes, socket, peer: FakePeer.instances[0]! };
}

test('starting_asks_for_echo_cancelled_audio_and_sends_one_offer_on_the_session_socket', async () => {
	const { getUserMedia, track, restore: undo } = installLiveFakes();
	restore = undo;
	await voice.start(call);
	await settle();

	expect(getUserMedia).toHaveBeenCalledWith({
		audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
	});
	const peer = FakePeer.instances[0]!;
	expect(peer.transceivers).toEqual([
		{ track, init: expect.objectContaining({ direction: 'sendrecv' }) }
	]);
	expect(peer.channels.map((channel) => channel.label)).toEqual(['oai-events']);
	const socket = FakeSocket.instances[0]!;
	expect(socket.url).toMatch(/^wss?:\/\/[^/]+\/api\/sessions\/lesson%20one\/live$/);
	expect(voice.status).toBe('connecting');
	socket.open();
	expect(socket.sent).toEqual([{ type: 'offer', sdp: 'local-offer', ...call }]);
});

test('the_answer_is_applied_and_the_call_goes_live_once_connected', async () => {
	const { peer } = await goLive();

	expect(peer.remote).toEqual({ type: 'answer', sdp: 'remote-answer' });
	expect(voice.status).toBe('live');
});

test('captions_grow_with_deltas_and_a_transcript_replaces_and_closes_them', async () => {
	const { socket } = await goLive();
	socket.receive({ type: 'delta', role: 'user', delta: 'What is ' });
	socket.receive({ type: 'delta', role: 'user', delta: 'a tangent' });
	socket.receive({ type: 'delta', role: 'assistant', delta: 'A line' });
	expect(voice.captions.map(({ role, text, final }) => [role, text, final])).toEqual([
		['user', 'What is a tangent', false],
		['assistant', 'A line', false]
	]);

	socket.receive({ type: 'transcript', role: 'user', text: 'What is a tangent?' });
	socket.receive({ type: 'transcript', role: 'assistant', text: 'A line that touches.' });
	socket.receive({ type: 'transcript', role: 'user', text: 'Thanks.' });
	expect(voice.captions.map(({ role, text, final }) => [role, text, final])).toEqual([
		['user', 'What is a tangent?', true],
		['assistant', 'A line that touches.', true],
		['user', 'Thanks.', true]
	]);
});

test('muting_turns_the_microphone_track_off_and_on', async () => {
	const { track } = await goLive();

	voice.toggleMute();
	expect(track.enabled).toBe(false);
	expect(voice.muted).toBe(true);
	voice.toggleMute();
	expect(track.enabled).toBe(true);
});

test('hanging_up_stops_the_microphone_at_once_then_waits_for_closed_before_reloading', async () => {
	const { socket, track, peer } = await goLive();
	const hangUp = voice.hangUp();
	await settle();

	expect(track.stop).toHaveBeenCalled();
	expect(peer.closed).toBe(true);
	expect(socket.sent.at(-1)).toEqual({ type: 'stop' });
	expect(voice.status).toBe('ending');
	expect(saved).not.toHaveBeenCalled();

	socket.receive({ type: 'transcript', role: 'user', text: 'Last words.' });
	socket.receive({ type: 'closed' });
	await hangUp;
	expect(socket.closed).toBe(true);
	expect(voice.status).toBe('idle');
	expect(saved).toHaveBeenCalledTimes(1);
	expect(voice.captions).toEqual([]);
});

test('hanging_up_reloads_when_the_socket_closes_without_a_closed_message', async () => {
	const { socket } = await goLive();
	const hangUp = voice.hangUp();
	socket.serverClose();
	await hangUp;
	expect(voice.error).toContain('Could not confirm');

	expect(saved).toHaveBeenCalledTimes(1);
	expect(voice.status).toBe('idle');
});

test('hanging_up_gives_up_waiting_for_the_server_after_a_bounded_time', async () => {
	const { socket } = await goLive();
	vi.useFakeTimers();
	const hangUp = voice.hangUp();
	await vi.advanceTimersByTimeAsync(7_999);
	expect(voice.status).toBe('ending');
	await vi.advanceTimersByTimeAsync(2);
	await hangUp;
	expect(voice.error).toContain('Could not confirm');

	expect(socket.closed).toBe(true);
	expect(voice.status).toBe('idle');
	expect(saved).toHaveBeenCalledTimes(1);
});

test('a_blocked_microphone_explains_itself_and_opens_no_socket', async () => {
	({ restore } = installLiveFakes({ micError: new DOMException('denied', 'NotAllowedError') }));
	await voice.start(call);

	expect(voice.error).toBe('Microphone access was blocked. Allow it and try again.');
	expect(voice.status).toBe('idle');
	expect(FakeSocket.instances).toEqual([]);
});

test('a_missing_microphone_is_reported', async () => {
	({ restore } = installLiveFakes({ micError: new DOMException('none', 'NotFoundError') }));
	await voice.start(call);

	expect(voice.error).toBe('No microphone was found.');
});

test('a_server_error_ends_the_call_with_its_message_and_releases_everything', async () => {
	const { socket, track, peer } = await goLive();
	socket.receive({ type: 'error', message: 'Codex is not signed in.' });

	expect(voice.error).toBe('Codex is not signed in.');
	expect(voice.status).toBe('idle');
	expect(track.stop).toHaveBeenCalled();
	expect(peer.closed).toBe(true);
	expect(socket.closed).toBe(true);
	expect(saved).toHaveBeenCalledTimes(1);
});

test('the_server_closing_a_live_call_reloads_the_saved_transcript', async () => {
	const { socket, track } = await goLive();
	socket.receive({ type: 'delta', role: 'user', delta: 'Hello' });
	socket.receive({ type: 'closed' });
	await settle();

	expect(voice.status).toBe('idle');
	expect(voice.error).toBeUndefined();
	expect(track.stop).toHaveBeenCalled();
	expect(saved).toHaveBeenCalledTimes(1);
	expect(voice.captions).toEqual([]);
});

test('a_socket_that_drops_before_the_call_is_live_reports_a_failed_start', async () => {
	({ restore } = installLiveFakes());
	await voice.start(call);
	await settle();
	FakeSocket.instances[0]!.serverClose();

	expect(voice.error).toBe('Live voice could not start.');
	expect(voice.status).toBe('idle');
});

test('a_connection_that_fails_ends_the_call', async () => {
	const { peer } = await goLive();
	peer.fail();

	expect(voice.error).toBe('The voice connection was lost.');
	expect(voice.status).toBe('idle');
});

test('a_call_that_never_connects_times_out', async () => {
	({ restore } = installLiveFakes());
	vi.useFakeTimers();
	await voice.start(call);
	await vi.advanceTimersByTimeAsync(20_001);

	expect(voice.error).toBe('Could not connect. Try again.');
	expect(voice.status).toBe('idle');
	expect(FakePeer.instances[0]!.closed).toBe(true);
});

test('disposing_a_live_call_sends_stop_and_closes_everything_without_reloading', async () => {
	const { socket, track, peer } = await goLive();
	voice.dispose();

	expect(socket.sent.at(-1)).toEqual({ type: 'stop' });
	expect(socket.closed).toBe(true);
	expect(track.stop).toHaveBeenCalled();
	expect(peer.closed).toBe(true);
	expect(voice.status).toBe('idle');
	expect(saved).not.toHaveBeenCalled();
});

test('hanging_up_before_the_microphone_answers_releases_it_when_it_arrives', async () => {
	const fakes = installLiveFakes();
	restore = fakes.restore;
	const { track } = fakes;
	const start = voice.start(call);
	await voice.hangUp();
	await start;

	expect(track.stop).toHaveBeenCalled();
	expect(FakeSocket.instances).toEqual([]);
	expect(voice.status).toBe('idle');
});

test('leaving_the_page_ends_a_live_call', async () => {
	const { socket, track } = await goLive();
	window.dispatchEvent(new Event('pagehide'));

	expect(socket.closed).toBe(true);
	expect(track.stop).toHaveBeenCalled();
	expect(voice.status).toBe('idle');
});

test('muting_before_permission_arrives_keeps_the_new_track_silent', async () => {
	const fakes = installLiveFakes();
	restore = fakes.restore;
	const starting = voice.start(call);
	voice.toggleMute();
	await starting;
	expect(fakes.track.enabled).toBe(false);
	expect(voice.muted).toBe(true);
});

test('cancellation_discards_only_the_open_caption_for_that_speaker', async () => {
	const { socket } = await goLive();
	socket.receive({ type: 'transcript', role: 'user', text: 'Question on step one' });
	socket.receive({ type: 'delta', role: 'assistant', delta: 'Abandoned answer' });
	const abandonedId = voice.captions.at(-1)?.id;
	socket.receive({ type: 'cancelled', role: 'assistant' });
	socket.receive({ type: 'delta', role: 'assistant', delta: 'Answer on step two' });
	expect(voice.captions.at(-1)?.id).not.toBe(abandonedId);
	expect(voice.captions.map(({ text }) => text)).toEqual([
		'Question on step one',
		'Answer on step two'
	]);
	socket.receive({ type: 'transcript', role: 'assistant', text: 'Answer on step two.' });
	expect(voice.captions.every(({ final }) => final)).toBe(true);
});
