import { expect, test, vi } from 'vitest';
import { Terminal } from '@xterm/xterm';
import { getSettings } from '#lib/api/client.js';
import { LiveXterm } from './live-xterm.svelte.js';

vi.mock('#lib/api/client.js', async (importOriginal) => ({
	...(await importOriginal<typeof import('#lib/api/client.js')>()),
	getSettings: vi.fn()
}));

test('the_socket_waits_for_the_saved_line_limit_so_a_long_replay_is_kept', async () => {
	let answer!: (settings: unknown) => void;
	vi.mocked(getSettings).mockReturnValue(new Promise((resolve) => (answer = resolve)) as never);
	const open = vi.spyOn(Terminal.prototype, 'open');
	const limits: unknown[] = [];
	vi.stubGlobal(
		'WebSocket',
		class extends EventTarget {
			close = vi.fn();
			constructor() {
				super();
				limits.push((open.mock.contexts[0] as Terminal).options.scrollback);
			}
		}
	);
	const host = document.createElement('div');
	document.body.append(host);
	const live = new LiveXterm('t-1', vi.fn());
	const closed = new LiveXterm('t-2', vi.fn());
	live.attach(host);
	closed.attach(host);
	closed.dispose();
	expect(limits).toEqual([]);
	answer({ terminal: { scrollback_lines: 20_000 } });
	await vi.waitFor(() => expect(limits).toEqual([20_000]));
	live.dispose();
	host.remove();
});
