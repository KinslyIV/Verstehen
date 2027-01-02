import { vi } from 'vitest';

export class FakeSocket {
	static OPEN = 1;
	static instances: FakeSocket[] = [];
	readyState = 0;
	sent: Record<string, unknown>[] = [];
	closed = false;
	onopen: (() => void) | null = null;
	onmessage: ((event: { data: string }) => void) | null = null;
	onclose: (() => void) | null = null;

	constructor(public url: string) {
		FakeSocket.instances.push(this);
	}
	send(data: string) {
		this.sent.push(JSON.parse(data));
	}
	close() {
		this.closed = true;
		this.readyState = 3;
	}
	open() {
		this.readyState = FakeSocket.OPEN;
		this.onopen?.();
	}
	receive(message: Record<string, unknown>) {
		this.onmessage?.({ data: JSON.stringify(message) });
	}
	serverClose() {
		this.readyState = 3;
		this.onclose?.();
	}
}

export class FakePeer {
	static instances: FakePeer[] = [];
	connectionState = 'new';
	closed = false;
	transceivers: { track: unknown; init: unknown }[] = [];
	channels: { label: string; close: () => void }[] = [];
	remote?: { type: string; sdp: string };
	ontrack: ((event: unknown) => void) | null = null;
	onconnectionstatechange: (() => void) | null = null;

	constructor() {
		FakePeer.instances.push(this);
	}
	addTransceiver(track: unknown, init: unknown) {
		this.transceivers.push({ track, init });
	}
	createDataChannel(label: string) {
		const channel = { label, close: vi.fn() };
		this.channels.push(channel);
		return channel;
	}
	async createOffer() {
		return { type: 'offer', sdp: 'local-offer' };
	}
	async setLocalDescription() {}
	async setRemoteDescription(description: { type: string; sdp: string }) {
		this.remote = description;
	}
	close() {
		this.closed = true;
	}
	connect() {
		this.connectionState = 'connected';
		this.onconnectionstatechange?.();
	}
	fail() {
		this.connectionState = 'failed';
		this.onconnectionstatechange?.();
	}
}

export const fakeTrack = () => ({ enabled: true, stop: vi.fn() });

/** Replaces the microphone, WebRTC, WebSocket and audio playback with fakes; returns the track. */
export function installLiveFakes(options: { micError?: DOMException } = {}) {
	FakeSocket.instances = [];
	FakePeer.instances = [];
	const track = fakeTrack();
	const stream = { getAudioTracks: () => [track], getTracks: () => [track] };
	const getUserMedia = vi.fn(async () => {
		if (options.micError) throw options.micError;
		return stream as unknown as MediaStream;
	});
	const spies = [
		vi.spyOn(navigator.mediaDevices, 'getUserMedia').mockImplementation(getUserMedia),
		vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
	];
	vi.stubGlobal('WebSocket', FakeSocket);
	vi.stubGlobal('RTCPeerConnection', FakePeer);
	const restore = () => {
		for (const spy of spies) spy.mockRestore();
		vi.unstubAllGlobals();
	};
	return { track, getUserMedia, restore };
}

/** Lets the microphone, offer and socket promises run. */
export const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0));
