import type { Terminal } from '@xterm/xterm';

/** Closed while scrollback is replayed, so xterm's replies to old queries never reach the live PTY. */
export function createReplayGate(terminal: Pick<Terminal, 'write'>, onLive: () => void) {
	let replaying = true;
	return {
		get allowsInput() {
			return !replaying;
		},
		start() {
			replaying = true;
		},
		/** Reopens once xterm has parsed every replayed byte, so every reply was already suppressed. */
		end() {
			terminal.write('', () => {
				replaying = false;
				onLive();
			});
		}
	};
}
