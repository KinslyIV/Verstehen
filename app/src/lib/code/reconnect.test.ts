import { expect, test } from 'vitest';
import { decideReconnect, LAGGED_CLOSE_CODE, MAX_LAG_RECONNECTS } from './reconnect.js';

const dropped = {
	exited: false,
	everOpened: true,
	attempt: 0,
	openForMs: 100,
	closeCode: 1006,
	lagCloses: 0
};

test('an_exited_terminal_never_reconnects', () => {
	expect(decideReconnect({ ...dropped, exited: true })).toEqual({ kind: 'none' });
});

test('a_dropped_socket_retries_with_growing_delays_then_gives_up', () => {
	expect(decideReconnect(dropped)).toEqual({
		kind: 'retry',
		delayMs: 500,
		attempt: 1,
		lagCloses: 0
	});
	expect(decideReconnect({ ...dropped, attempt: 1 })).toEqual({
		kind: 'retry',
		delayMs: 1000,
		attempt: 2,
		lagCloses: 0
	});
	expect(decideReconnect({ ...dropped, attempt: 2 })).toEqual({
		kind: 'retry',
		delayMs: 2000,
		attempt: 3,
		lagCloses: 0
	});
	expect(decideReconnect({ ...dropped, attempt: 3 })).toEqual({ kind: 'disconnected' });
});

test('a_connection_that_stayed_up_starts_the_retries_over', () => {
	expect(decideReconnect({ ...dropped, attempt: 3, openForMs: 6000 })).toEqual({
		kind: 'retry',
		delayMs: 500,
		attempt: 1,
		lagCloses: 0
	});
});

test('a_socket_that_never_opened_is_a_stale_terminal_and_does_not_retry', () => {
	expect(decideReconnect({ ...dropped, everOpened: false, openForMs: null })).toEqual({
		kind: 'disconnected'
	});
});

test('recurring_lag_closes_give_up_even_when_each_connection_stayed_up', () => {
	let lagCloses = 0;
	let decision = decideReconnect({
		...dropped,
		closeCode: LAGGED_CLOSE_CODE,
		openForMs: 60_000,
		lagCloses
	});
	while (decision.kind === 'retry') {
		lagCloses = decision.lagCloses;
		decision = decideReconnect({
			...dropped,
			closeCode: LAGGED_CLOSE_CODE,
			openForMs: 60_000,
			lagCloses
		});
	}
	expect(lagCloses).toBe(MAX_LAG_RECONNECTS);
	expect(decision).toEqual({ kind: 'disconnected' });
});
