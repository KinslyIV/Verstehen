import { liveWebSocketUrl } from '#lib/api/client.js';

export type LiveStatus = 'idle' | 'connecting' | 'live' | 'ending';
export type LiveRole = 'user' | 'assistant';
export interface LiveCaption {
	id: number;
	role: LiveRole;
	text: string;
	final: boolean;
}

export interface LiveOptions {
	segmentId: string;
	shareWithTutor: boolean;
	shares?: Record<string, boolean>;
	pendingShares?: () => Promise<void>[];
}

const CONNECT_TIMEOUT_MS = 20_000;
const SAVE_UNCONFIRMED = 'Could not confirm that your transcript was saved. Check side chat.';
const SAVE_TIMEOUT_MS = 8_000;
const MAX_CAPTIONS = 50;

/** One voice call's browser resources; they are released together and never reused. */
interface Call {
	shares: Record<string, boolean>;
	offerSent: boolean;
	stream?: MediaStream;
	pc?: RTCPeerConnection;
	channel?: RTCDataChannel;
	socket?: WebSocket;
	audio: HTMLAudioElement;
	connectTimer?: ReturnType<typeof setTimeout>;
	/** Set while hanging up: resolves the wait for the server's `closed`. */
	confirm?: () => void;
}

const isRole = (value: unknown): value is LiveRole => value === 'user' || value === 'assistant';

/** A live voice conversation in one session's side chat: the microphone and reply audio over
 * WebRTC, and the offer, answer, captions and saving over the session's `/live` WebSocket.
 */
export class LiveVoice {
	status = $state<LiveStatus>('idle');
	muted = $state(false);
	captions = $state.raw<LiveCaption[]>([]);
	error = $state<string>();
	private call?: Call;
	private nextCaption = 0;

	constructor(
		private sessionId: string,
		private saved: () => Promise<void>
	) {}

	async start(options: LiveOptions): Promise<void> {
		if (this.status !== 'idle') return;
		const call: Call = {
			audio: new Audio(),
			shares: { ...options.shares, [options.segmentId]: options.shareWithTutor },
			offerSent: false
		};
		this.call = call;
		this.status = 'connecting';
		this.error = undefined;
		this.captions = [];
		this.muted = false;
		window.addEventListener('pagehide', this.dispose);
		try {
			if (!navigator.mediaDevices?.getUserMedia || typeof RTCPeerConnection === 'undefined')
				throw new Error('Live voice is not supported here.');
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
			});
			call.stream = stream;
			if (this.call !== call) return stopTracks(stream);
			call.connectTimer = setTimeout(
				() => this.fail(call, 'Could not connect. Try again.'),
				CONNECT_TIMEOUT_MS
			);
			const pc = new RTCPeerConnection();
			call.pc = pc;
			const track = stream.getAudioTracks()[0]!;
			track.enabled = !this.muted;
			pc.addTransceiver(track, { direction: 'sendrecv', streams: [stream] });
			call.channel = pc.createDataChannel('oai-events');
			pc.ontrack = (event) => this.play(call, event);
			pc.onconnectionstatechange = () => this.connectionChanged(call);
			const offer = await pc.createOffer();
			await pc.setLocalDescription(offer);
			if (this.call !== call) return;
			this.open(call, options, offer.sdp ?? '');
		} catch (error) {
			this.fail(call, startMessage(error));
		}
	}

	toggleMute(): void {
		this.muted = !this.muted;
		for (const track of this.call?.stream?.getAudioTracks() ?? []) track.enabled = !this.muted;
	}

	setShare(segmentId: string, shareWithTutor: boolean): boolean {
		const call = this.call;
		if (!call || this.status === 'ending') return false;
		call.shares[segmentId] = shareWithTutor;
		if (!call.offerSent || call.socket?.readyState !== WebSocket.OPEN) return false;
		call.socket.send(JSON.stringify({ type: 'share', segmentId, shareWithTutor }));
		return true;
	}

	/** Stops the microphone and audio at once, then waits briefly for the server to save the
	 * transcript before reloading the side chat.
	 */
	async hangUp(): Promise<void> {
		const call = this.call;
		if (!call || this.status === 'ending') return;
		this.status = 'ending';
		const socket = call.socket;
		const confirmed =
			call.offerSent && socket?.readyState === WebSocket.OPEN ? this.confirmation(call) : undefined;
		stopMedia(call);
		if (confirmed) {
			socket!.send(JSON.stringify({ type: 'stop' }));
			await confirmed;
		}
		if (this.call !== call) return;
		this.finish(call);
		await this.reload();
	}

	/** Immediate teardown for leaving the lesson or the page; nothing is awaited. */
	dispose = (): void => {
		const call = this.call;
		if (!call) return;
		call.confirm?.();
		stopMedia(call);
		sendStop(call);
		this.finish(call);
	};

	private open(call: Call, options: LiveOptions, sdp: string): void {
		const socket = new WebSocket(liveWebSocketUrl(this.sessionId));
		call.socket = socket;
		socket.onopen = async () => {
			let saves = options.pendingShares?.() ?? [];
			while (saves.length && this.call === call && this.status !== 'ending') {
				await Promise.all(saves);
				saves = options.pendingShares?.() ?? [];
			}
			if (this.call !== call || this.status === 'ending' || socket.readyState !== WebSocket.OPEN)
				return;
			const { segmentId } = options;
			socket.send(
				JSON.stringify({ type: 'offer', segmentId, sdp, shareWithTutor: call.shares[segmentId] })
			);
			call.offerSent = true;
			for (const [segment, share] of Object.entries(call.shares)) {
				if (segment !== segmentId) this.setShare(segment, share);
			}
		};
		socket.onmessage = (event) => this.received(call, event.data);
		socket.onclose = () => this.socketClosed(call, false);
	}

	private play(call: Call, event: RTCTrackEvent): void {
		if (this.call !== call) return;
		call.audio.srcObject = event.streams[0] ?? new MediaStream([event.track]);
		call.audio.play().catch(() => {
			if (this.call === call) this.error = 'The reply audio was blocked from playing.';
		});
	}

	private connectionChanged(call: Call): void {
		if (this.call !== call) return;
		const state = call.pc?.connectionState;
		if (state === 'connected' && this.status === 'connecting') {
			clearTimeout(call.connectTimer);
			this.status = 'live';
		} else if (state === 'failed') this.fail(call, 'The voice connection was lost.');
	}

	private received(call: Call, data: unknown): void {
		if (this.call !== call || typeof data !== 'string') return;
		let message: Record<string, unknown>;
		try {
			message = JSON.parse(data);
		} catch {
			return;
		}
		const { type, role, text, delta, sdp } = message;
		if (type === 'answer' && typeof sdp === 'string') {
			call.pc
				?.setRemoteDescription({ type: 'answer', sdp })
				.catch(() => this.fail(call, 'The voice connection could not be set up.'));
		} else if (type === 'delta' && isRole(role) && typeof delta === 'string') {
			this.caption(role, delta, false);
		} else if (type === 'transcript' && isRole(role) && typeof text === 'string') {
			this.caption(role, text, true);
		} else if (type === 'cancelled' && isRole(role)) {
			this.captions = this.captions.filter((caption) => caption.role !== role || caption.final);
		} else if (type === 'error') {
			const reason = typeof message.message === 'string' ? message.message : 'Live voice failed.';
			if (this.status === 'ending') {
				this.error = reason;
				call.confirm?.();
			} else this.fail(call, reason);
		} else if (type === 'closed') this.socketClosed(call, true);
	}

	private socketClosed(call: Call, confirmed: boolean): void {
		if (this.call !== call) return;
		if (!confirmed) this.error ??= SAVE_UNCONFIRMED;
		if (this.status === 'ending') call.confirm?.();
		else if (this.status === 'connecting') this.fail(call, 'Live voice could not start.');
		else this.end(call);
	}

	/** Open captions grow with deltas; a transcript replaces and closes its speaker's open one. */
	private caption(role: LiveRole, text: string, final: boolean): void {
		const open = this.captions.findLast((caption) => caption.role === role && !caption.final);
		const next = open
			? this.captions.map((caption) =>
					caption === open ? { ...open, text: final ? text : open.text + text, final } : caption
				)
			: [...this.captions, { id: this.nextCaption++, role, text, final }];
		this.captions = next.slice(-MAX_CAPTIONS);
	}

	private confirmation(call: Call): Promise<void> {
		return new Promise((resolve) => {
			const timer = setTimeout(() => {
				if (this.call === call) this.error ??= SAVE_UNCONFIRMED;
				resolve();
			}, SAVE_TIMEOUT_MS);
			call.confirm = () => {
				clearTimeout(timer);
				resolve();
			};
		});
	}

	private fail(call: Call, message: string): void {
		if (this.call !== call) return;
		this.error = message;
		stopMedia(call);
		sendStop(call);
		this.finish(call);
		void this.saved();
	}

	/** The server ended the conversation (idle timeout or its own close): it saved what it had. */
	private end(call: Call): void {
		stopMedia(call);
		this.finish(call);
		void this.reload();
	}

	private async reload(): Promise<void> {
		await this.saved();
		if (!this.call && !this.error) this.captions = [];
	}

	private finish(call: Call): void {
		window.removeEventListener('pagehide', this.dispose);
		closeSocket(call);
		this.call = undefined;
		this.status = 'idle';
	}
}

function stopTracks(stream: MediaStream): void {
	for (const track of stream.getTracks()) track.stop();
}

function stopMedia(call: Call): void {
	clearTimeout(call.connectTimer);
	if (call.stream) stopTracks(call.stream);
	if (call.pc) {
		call.pc.ontrack = null;
		call.pc.onconnectionstatechange = null;
		call.channel?.close();
		call.pc.close();
	}
	call.audio.pause();
	call.audio.srcObject = null;
}

function sendStop(call: Call): void {
	if (call.offerSent && call.socket?.readyState === WebSocket.OPEN)
		call.socket.send(JSON.stringify({ type: 'stop' }));
}

function closeSocket(call: Call): void {
	const socket = call.socket;
	if (!socket) return;
	socket.onopen = socket.onmessage = socket.onclose = null;
	socket.close();
}

function startMessage(error: unknown): string {
	if (error instanceof DOMException) {
		if (error.name === 'NotAllowedError' || error.name === 'SecurityError')
			return 'Microphone access was blocked. Allow it and try again.';
		if (error.name === 'NotFoundError' || error.name === 'OverconstrainedError')
			return 'No microphone was found.';
	}
	return error instanceof Error ? error.message : 'Live voice could not start.';
}
