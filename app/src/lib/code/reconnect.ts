export const RECONNECT_DELAYS_MS = [500, 1000, 2000];
export const STABLE_CONNECTION_MS = 5000;

export interface SocketClose {
	exited: boolean;
	everOpened: boolean;
	attempt: number;
	openForMs: number | null;
}

export type ReconnectDecision =
	{ kind: 'none' } | { kind: 'retry'; delayMs: number; attempt: number } | { kind: 'disconnected' };

/** What a terminal socket does after it closes: stay put, retry with backoff, or give up. */
export function decideReconnect(close: SocketClose): ReconnectDecision {
	if (close.exited) return { kind: 'none' };
	if (!close.everOpened) return { kind: 'disconnected' };
	const stable = close.openForMs !== null && close.openForMs >= STABLE_CONNECTION_MS;
	const attempt = stable ? 0 : close.attempt;
	const delayMs = RECONNECT_DELAYS_MS[attempt];
	if (delayMs === undefined) return { kind: 'disconnected' };
	return { kind: 'retry', delayMs, attempt: attempt + 1 };
}
