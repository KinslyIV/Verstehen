import { expect, test, vi } from 'vitest';
import { Terminal } from '@xterm/xterm';
import { createReplayGate } from './replay-gate.js';

function terminalWithGate() {
	const terminal = new Terminal({ allowProposedApi: true });
	const onLive = vi.fn();
	const gate = createReplayGate(terminal, onLive);
	const sent: string[] = [];
	terminal.onData((data) => {
		if (gate.allowsInput) sent.push(data);
	});
	return { terminal, gate, sent, onLive };
}

const write = (terminal: Terminal, data: string) =>
	new Promise<void>((resolve) => terminal.write(data, resolve));

test('queries_in_replayed_scrollback_get_no_reply_but_live_queries_do', async () => {
	const { terminal, gate, sent, onLive } = terminalWithGate();

	gate.start();
	terminal.write('old output\x1b[6n\x1b[c');
	gate.end();
	await write(terminal, '');
	expect(sent).toEqual([]);
	expect(gate.allowsInput).toBe(true);
	expect(onLive).toHaveBeenCalledTimes(1);

	await write(terminal, '\x1b[6n');
	expect(sent).toEqual(['\x1b[1;11R']);
});

test('input_stays_blocked_until_the_replayed_bytes_are_parsed', async () => {
	const terminal = new Terminal({ allowProposedApi: true });
	const onLive = vi.fn();
	const gate = createReplayGate(terminal, onLive);
	gate.start();
	terminal.write('x'.repeat(100_000));
	gate.end();
	expect(gate.allowsInput).toBe(false);
	expect(onLive).not.toHaveBeenCalled();
	await write(terminal, '');
	expect(gate.allowsInput).toBe(true);
	expect(onLive).toHaveBeenCalledTimes(1);
});
