export const RECONNECT_DELAYS_MS = [500, 1000, 2000];
export const STABLE_CONNECTION_MS = 5000;
export const LAGGED_CLOSE_CODE = 4001;
export const MAX_LAG_RECONNECTS = 3;

export interface SocketClose {
	exited: boolean;
	everOpened: boolean;
	attempt: number;
	openForMs: number | null;
	closeCode: number;
	lagCloses: number;
}

export type ReconnectDecision =
	| { kind: 'none' }
	| { kind: 'retry'; delayMs: number; attempt: number; lagCloses: number }
	| { kind: 'disconnected' };

/** What a terminal socket does after it closes: stay put, retry with backoff, or give up. */
export function decideReconnect(close: SocketClose): ReconnectDecision {
	if (close.exited) return { kind: 'none' };
	if (!close.everOpened) return { kind: 'disconnected' };
	if (close.closeCode === LAGGED_CLOSE_CODE) {
		if (close.lagCloses >= MAX_LAG_RECONNECTS) return { kind: 'disconnected' };
		const delayMs = RECONNECT_DELAYS_MS[close.lagCloses]!;
		return { kind: 'retry', delayMs, attempt: close.attempt, lagCloses: close.lagCloses + 1 };
	}
	const stable = close.openForMs !== null && close.openForMs >= STABLE_CONNECTION_MS;
	const attempt = stable ? 0 : close.attempt;
	const delayMs = RECONNECT_DELAYS_MS[attempt];
	if (delayMs === undefined) return { kind: 'disconnected' };
	return { kind: 'retry', delayMs, attempt: attempt + 1, lagCloses: close.lagCloses };
}
