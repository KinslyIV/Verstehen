import type { Terminal } from '@xterm/xterm';

export interface ReplaySize {
	cols: number;
	rows: number;
}

type Step =
	| { kind: 'reset'; after?: () => void }
	| { kind: 'write'; data: Uint8Array | string }
	| { kind: 'resize'; size: ReplaySize }
	| { kind: 'end' }
	| { kind: 'settle' };

/** Orders resets, writes, and replay resizes around xterm's async write callbacks, and suppresses
 * query replies until replay has finished parsing.
 */
export function createReplayGate(terminal: Pick<Terminal, 'write' | 'resize'>, onLive: () => void) {
	let replaying = true;
	let awaitingSettle = false;
	let waiting = false;
	let hasUnflushedWrite = false;
	let disposed = false;
	const queue: Step[] = [];

	const enqueue = (step: Step) => {
		if (disposed) return;
		queue.push(step);
		drain();
	};

	/** Defer out of xterm's `_innerWrite` so a queued resize cannot wipe its write buffer mid-loop. */
	const flushWith = (data: string, action?: () => void) => {
		waiting = true;
		terminal.write(data, () => {
			queueMicrotask(() => {
				waiting = false;
				hasUnflushedWrite = false;
				if (disposed) return;
				action?.();
				drain();
			});
		});
	};

	const drain = () => {
		while (!disposed && !waiting && queue.length > 0) {
			const step = queue[0]!;
			if (step.kind === 'write') {
				queue.shift();
				terminal.write(step.data);
				hasUnflushedWrite = true;
			} else if (step.kind === 'resize') {
				if (hasUnflushedWrite) {
					flushWith('');
					return;
				}
				queue.shift();
				terminal.resize(step.size.cols, step.size.rows);
			} else if (step.kind === 'reset') {
				queue.shift();
				flushWith('\x18\x1bc', step.after);
				return;
			} else if (step.kind === 'end') {
				queue.shift();
				flushWith('', () => {
					replaying = false;
					if (!awaitingSettle) onLive();
				});
				return;
			} else {
				queue.shift();
				flushWith('', () => {
					awaitingSettle = false;
					onLive();
				});
				return;
			}
		}
	};

	return {
		get allowsInput() {
			return !replaying;
		},
		/** Queue CAN + RIS so xterm's parser and buffers reset after any pending writes settle. */
		reset(after?: () => void) {
			replaying = true;
			awaitingSettle = false;
			enqueue({ kind: 'reset', after });
		},
		write(data: Uint8Array | string) {
			enqueue({ kind: 'write', data });
		},
		/** `undelivered` means output laid out at the same size follows; `onLive` then waits for `settle`. */
		start(size?: ReplaySize, undelivered = false) {
			replaying = true;
			awaitingSettle = undelivered;
			if (size) enqueue({ kind: 'resize', size });
		},
		/** Later output waits behind this barrier so async handlers finish at the previous width. */
		resize(size?: ReplaySize) {
			if (size) enqueue({ kind: 'resize', size });
		},
		/** Reopens once xterm has parsed every replayed byte, so every reply was already suppressed. */
		end() {
			enqueue({ kind: 'end' });
		},
		settle() {
			enqueue({ kind: 'settle' });
		},
		dispose() {
			disposed = true;
			queue.length = 0;
		}
	};
}
