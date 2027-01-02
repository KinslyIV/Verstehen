import type { Page } from '@playwright/test';

export interface LiveProbe {
	constraints: unknown;
	transceiver: { kind: string; direction: string } | null;
	channel: string | null;
	socketUrl: string | null;
	sent: Record<string, unknown>[];
	remoteAnswer: string | null;
	micStopped: boolean;
	micEnabled: boolean;
	peerClosed: boolean;
	socketClosed: boolean;
	failNextWith: string | null;
	silentClose: boolean;
}

/** Fakes the microphone, WebRTC and the session's `/live` socket; the page reads `window.__live`. */
export async function installFakeLive(page: Page) {
	await page.addInitScript(() => {
		const probe: LiveProbe = {
			constraints: null,
			transceiver: null,
			channel: null,
			socketUrl: null,
			sent: [],
			remoteAnswer: null,
			micStopped: false,
			micEnabled: true,
			peerClosed: false,
			socketClosed: false,
			failNextWith: null,
			silentClose: false
		};
		(window as unknown as { __live: LiveProbe }).__live = probe;
		const audioStream = () =>
			new AudioContext().createMediaStreamDestination().stream as MediaStream;
		let microphone: MediaStreamTrack | undefined;
		navigator.mediaDevices.getUserMedia = async (constraints) => {
			probe.constraints = constraints;
			const stream = audioStream();
			microphone = stream.getAudioTracks()[0]!;
			const stop = microphone.stop.bind(microphone);
			microphone.stop = () => {
				probe.micStopped = true;
				stop();
			};
			Object.defineProperty(microphone, 'enabled', {
				get: () => probe.micEnabled,
				set: (value: boolean) => (probe.micEnabled = value)
			});
			return stream;
		};
		class FakePeer {
			connectionState = 'new';
			ontrack: ((event: unknown) => void) | null = null;
			onconnectionstatechange: (() => void) | null = null;
			addTransceiver(track: MediaStreamTrack, init: { direction: string }) {
				probe.transceiver = { kind: track.kind, direction: init.direction };
			}
			createDataChannel(label: string) {
				probe.channel = label;
				return { close() {} };
			}
			async createOffer() {
				return { type: 'offer', sdp: 'v=0 fake-offer' };
			}
			async setLocalDescription() {}
			async setRemoteDescription(description: { sdp: string }) {
				probe.remoteAnswer = description.sdp;
				setTimeout(() => {
					this.connectionState = 'connected';
					this.onconnectionstatechange?.();
					const reply = audioStream();
					this.ontrack?.({ streams: [reply], track: reply.getAudioTracks()[0] });
				}, 50);
			}
			close() {
				probe.peerClosed = true;
			}
		}
		const NativeSocket = window.WebSocket;
		class FakeLiveSocket {
			static CONNECTING = 0;
			static OPEN = 1;
			static CLOSING = 2;
			static CLOSED = 3;
			readyState = 0;
			onopen: (() => void) | null = null;
			onmessage: ((event: { data: string }) => void) | null = null;
			onclose: (() => void) | null = null;
			constructor(url: string) {
				if (!url.endsWith('/live')) return new NativeSocket(url) as unknown as FakeLiveSocket;
				probe.socketUrl = url;
				setTimeout(() => {
					this.readyState = 1;
					this.onopen?.();
				}, 20);
			}
			private emit(message: Record<string, unknown>, after = 0) {
				setTimeout(() => this.onmessage?.({ data: JSON.stringify(message) }), after);
			}
			send(data: string) {
				const message = JSON.parse(data);
				probe.sent.push(message);
				if (message.type === 'offer') {
					if (probe.failNextWith) {
						this.emit({ type: 'error', message: probe.failNextWith }, 30);
						probe.failNextWith = null;
						return;
					}
					this.emit({ type: 'answer', sdp: 'v=0 fake-answer' }, 30);
					this.emit({ type: 'delta', role: 'user', delta: 'What is a tan' }, 200);
					this.emit({ type: 'delta', role: 'user', delta: 'gent' }, 220);
					this.emit({ type: 'transcript', role: 'user', text: 'What is a tangent?' }, 240);
					this.emit({ type: 'delta', role: 'assistant', delta: 'A tangent matches ' }, 260);
				} else if (message.type === 'stop') {
					this.emit(
						{
							type: 'transcript',
							role: 'assistant',
							text: 'A tangent matches the slope of the curve at that point.'
						},
						100
					);
					if (!probe.silentClose) this.emit({ type: 'closed' }, 200);
				}
			}
			close() {
				this.readyState = 3;
				probe.socketClosed = true;
			}
		}
		Object.assign(window, { RTCPeerConnection: FakePeer, WebSocket: FakeLiveSocket });
	});
}

export const liveProbe = (page: Page) =>
	page.evaluate(() => (window as unknown as { __live: LiveProbe }).__live);

export const setProbe = (page: Page, patch: Partial<LiveProbe>) =>
	page.evaluate(
		(values) => Object.assign((window as unknown as { __live: LiveProbe }).__live, values),
		patch
	);
