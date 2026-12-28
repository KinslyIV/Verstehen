import type { Terminal } from '@xterm/xterm';

export interface ReplaySize {
	cols: number;
	rows: number;
}

/** Closed while scrollback is replayed, so xterm's replies to old queries never reach the live PTY.
 * Each part is laid out for the size sent before it: xterm takes that first, and `onLive` refits.
 */
export function createReplayGate(terminal: Pick<Terminal, 'write' | 'resize'>, onLive: () => void) {
	let replaying = true;
	let awaitingSettle = false;
	return {
		get allowsInput() {
			return !replaying;
		},
		/** `undelivered` means output laid out at the same size follows; `onLive` then waits for `settle`. */
		start(size?: ReplaySize, undelivered = false) {
			replaying = true;
			awaitingSettle = undelivered;
			if (size) terminal.resize(size.cols, size.rows);
		},
		/** Later output was laid out for `size`; xterm parses what it already has at the old one first. */
		resize(size?: ReplaySize) {
			if (size) terminal.resize(size.cols, size.rows);
		},
		/** Reopens once xterm has parsed every replayed byte, so every reply was already suppressed. */
		end() {
			terminal.write('', () => {
				replaying = false;
				if (!awaitingSettle) onLive();
			});
		},
		settle() {
			terminal.write('', () => {
				awaitingSettle = false;
				onLive();
			});
		}
	};
}
