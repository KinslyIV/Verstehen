import { access, writeFile } from 'node:fs/promises';
import { basename, resolve } from 'node:path';
import { deflateSync } from 'node:zlib';
import type { Locator } from '@playwright/test';
import { test, expect } from '../fixtures';
import { expectPrompt, loneMarkerRows } from '../terminal';

function crc32(data: Buffer): number {
	let crc = 0xffffffff;
	for (const byte of data) {
		crc ^= byte;
		for (let i = 0; i < 8; i++) crc = crc & 1 ? 0xedb88320 ^ (crc >>> 1) : crc >>> 1;
	}
	return (crc ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, data: Buffer): Buffer {
	const typeBytes = Buffer.from(type, 'ascii');
	const length = Buffer.alloc(4);
	length.writeUInt32BE(data.length, 0);
	const crc = Buffer.alloc(4);
	crc.writeUInt32BE(crc32(Buffer.concat([typeBytes, data])), 0);
	return Buffer.concat([length, typeBytes, data, crc]);
}

function solidPng(r: number, g: number, b: number, size = 24): Buffer {
	const ihdr = Buffer.alloc(13);
	ihdr.writeUInt32BE(size, 0);
	ihdr.writeUInt32BE(size, 4);
	ihdr[8] = 8;
	ihdr[9] = 2;
	const raw = Buffer.alloc(size * (1 + size * 3));
	for (let y = 0; y < size; y++) {
		const row = y * (1 + size * 3);
		for (let x = 0; x < size; x++) {
			raw[row + 1 + x * 3] = r;
			raw[row + 1 + x * 3 + 1] = g;
			raw[row + 1 + x * 3 + 2] = b;
		}
	}
	return Buffer.concat([
		Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
		pngChunk('IHDR', ihdr),
		pngChunk('IDAT', deflateSync(raw)),
		pngChunk('IEND', Buffer.alloc(0))
	]);
}

async function compositedColors(pane: Locator) {
	const png = await pane.screenshot({ animations: 'disabled' });
	return pane.evaluate(async (_element, bytes) => {
		const bitmap = await createImageBitmap(
			new Blob([new Uint8Array(bytes)], { type: 'image/png' })
		);
		const canvas = document.createElement('canvas');
		canvas.width = bitmap.width;
		canvas.height = bitmap.height;
		const ctx = canvas.getContext('2d')!;
		ctx.drawImage(bitmap, 0, 0);
		bitmap.close();
		const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
		let red = false;
		let green = false;
		let blue = false;
		for (let i = 0; i < data.length; i += 4) {
			const r = data[i]!;
			const g = data[i + 1]!;
			const b = data[i + 2]!;
			if (data[i + 3]! > 200) {
				if (r > 180 && g < 80 && b < 80) red = true;
				if (g > 180 && r < 80 && b < 80) green = true;
				if (b > 180 && r < 80 && g < 80) blue = true;
			}
		}
		return { red, green, blue };
	}, Array.from(png));
}

test.use({ script: 'verify/scripts/health.json', fakeFolderPicker: 'temp' });

test('code-session', async ({ page, projectFolder }) => {
	test.setTimeout(60_000);
	const terminalSockets: string[] = [];
	page.on('websocket', (socket) => {
		if (new URL(socket.url()).pathname.startsWith('/api/terminals/'))
			terminalSockets.push(socket.url());
	});
	await page.goto('/');
	await page.getByRole('button', { name: 'Choose session type' }).click();
	await page.getByTestId('sidebar-new-code').click();
	await expect(page.getByTestId('recent-code-folders')).toBeVisible();
	await page.getByTestId('choose-code-folder').click();

	await expect(page.getByTestId('code-folder-badge')).toHaveText(basename(projectFolder));
	await expect(page.getByTestId('code-folder-badge')).toHaveAttribute('title', projectFolder);
	await expect(page.getByTestId('code-pane-close')).toHaveCount(0);
	await expect(page.getByTestId('code-tab').first()).toHaveText('Shell');
	await expect(page.locator('[aria-placeholder="What do you want to learn?"]')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Toggle right panel' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await expect(page.getByTestId('phase-chip')).toHaveCount(0);
	const panes = page.locator('[data-terminal-pane]');
	await expect(panes).toHaveCount(1);
	await expectPrompt(panes.first(), basename(projectFolder));

	await panes.first().click();
	await page.keyboard.type('echo hi && touch .verify-hi');
	await page.keyboard.press('Enter');
	await expect(panes.first()).toContainText('hi');
	await expect
		.poll(() =>
			access(resolve(projectFolder, '.verify-hi')).then(
				() => true,
				() => false
			)
		)
		.toBe(true);
	await page.screenshot({
		path: test.info().outputPath('code-terminal.png'),
		animations: 'disabled'
	});

	await page.keyboard.type("printf 'keepalive-%s\\n' output");
	await page.keyboard.press('Enter');
	await expect(panes.first().locator('.xterm-rows')).toContainText('keepalive-output');
	const sessionUrl = page.url();
	const sessionPath = new URL(sessionUrl).pathname;
	expect(terminalSockets).toHaveLength(1);
	await page.getByRole('button', { name: 'Choose session type' }).click();
	await page.getByTestId('sidebar-new-code').click();
	await page.getByTestId('choose-code-folder').click();
	await expect(page).not.toHaveURL(sessionUrl);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	const beforeSessionReturn = terminalSockets.length;
	await page.locator(`a[href="${sessionPath}"]`).click();
	await expect(page).toHaveURL(sessionUrl);
	const returnedPane = panes.filter({ has: page.locator('.xterm') }).first();
	expect(await returnedPane.getAttribute('data-terminal-ready')).toBe('true');
	await expect(panes.first().locator('.xterm-rows')).toContainText('keepalive-output');
	expect(terminalSockets).toHaveLength(beforeSessionReturn);
	await page.screenshot({
		path: test.info().outputPath('code-session-return.png'),
		animations: 'disabled'
	});

	await page.getByTestId('code-split-right').click();
	await expect(page.getByTestId('code-split-right-agent-shell')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('code-split-picker.png'),
		animations: 'disabled'
	});
	await page.getByTestId('code-split-right-agent-shell').click();
	await expect(panes).toHaveCount(2);
	await expect(page.getByTestId('code-split-right')).toBeDisabled();
	await expect(page.getByTestId('code-split-down')).toBeDisabled();
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	await expect(panes.nth(1)).toContainText('project');
	const close = page.getByTestId('code-pane-close').first();
	await page.mouse.move(0, 0);
	await page.getByTestId('code-toolbar').hover();
	await expect(close).toHaveCSS('opacity', '0');
	await expect.poll(() => loneMarkerRows(panes.first())).toBe(0);
	await expect.poll(() => loneMarkerRows(panes.nth(1))).toBe(0);
	await page.screenshot({ path: test.info().outputPath('code-split.png'), animations: 'disabled' });
	await page.getByTestId('code-pane').first().hover();
	await expect(close).toHaveCSS('opacity', '1');
	await page.screenshot({
		path: test.info().outputPath('code-split-hover.png'),
		animations: 'disabled'
	});

	await page.getByTestId('code-add-tab').click();
	await page.getByTestId('code-add-agent-shell').click();
	await expect(page.getByTestId('code-tab')).toHaveCount(2);
	await expect(page.locator('[data-terminal-pane]')).toHaveCount(1);
	await expect(page.locator('[data-terminal-pane]').first()).toHaveAttribute(
		'data-terminal-ready',
		'true'
	);
	await expect(page.locator('[data-terminal-pane]').first()).toContainText('project');
	await page.screenshot({ path: test.info().outputPath('code-tabs.png'), animations: 'disabled' });

	const beforeTabReturn = terminalSockets.length;
	await page.getByTestId('code-tab').first().getByRole('button').first().click();
	await expect(panes).toHaveCount(2);
	await expect(panes.first()).toContainText('hi');
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	expect(terminalSockets).toHaveLength(beforeTabReturn);

	const sessionId = page.url().match(/\/session\/([^/?#]+)/)![1]!;
	const running = async () => {
		const { terminals } = (await (
			await page.request.get(`/api/code/sessions/${sessionId}`)
		).json()) as {
			terminals: { pane_id: string; terminal_id: string; exited: boolean }[];
		};
		return terminals.map(({ pane_id, terminal_id }) => ({ pane_id, terminal_id }));
	};
	const shellPid = async (label: string) => {
		await panes.first().click();
		await page.keyboard.type(`echo "${label}=$$"`);
		await page.keyboard.press('Enter');
		await expect(panes.first()).toContainText(new RegExp(`${label}=\\d+`));
		return (await panes.first().innerText()).match(new RegExp(`${label}=(\\d+)`))![1];
	};
	const pidBefore = await shellPid('PIDBEFORE');
	const terminalsBefore = await running();
	expect(terminalsBefore).toHaveLength(3);

	await page.reload();
	await expect(page.getByTestId('code-tab')).toHaveCount(2);
	await expect(page.getByTestId('code-folder-badge')).toHaveText(basename(projectFolder));
	await expect(panes).toHaveCount(2);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	expect(await shellPid('PIDAFTER')).toBe(pidBefore);
	expect(await running()).toEqual(terminalsBefore);

	await expect.poll(() => loneMarkerRows(panes.first())).toBe(0);
	await expect.poll(() => loneMarkerRows(panes.nth(1))).toBe(0);

	const cleanPaneId = (await panes.nth(1).getAttribute('data-pane-id'))!;
	const cleanTerminal = terminalsBefore.find((terminal) => terminal.pane_id === cleanPaneId)!;
	await panes.nth(1).click();
	await page.keyboard.type('exit');
	await page.keyboard.press('Enter');
	await expect(panes).toHaveCount(1);
	await expect(page.getByTestId('code-pane-exited')).toHaveCount(0);
	await expect(page.getByTestId('code-split-right')).toBeEnabled();
	await expect
		.poll(async () => (await running()).map((terminal) => terminal.terminal_id))
		.not.toContain(cleanTerminal.terminal_id);
	expect(await running()).toHaveLength(2);
	await page.reload();
	await expect(panes).toHaveCount(1);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await expect(page.getByTestId('code-tab')).toHaveCount(2);

	await page.getByTestId('code-split-right').click();
	await page.getByTestId('code-split-right-agent-shell').click();
	await expect(panes).toHaveCount(2);
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	await expect(panes.nth(1)).toContainText(basename(projectFolder));
	const terminalsSplit = await running();
	expect(terminalsSplit).toHaveLength(3);
	const secondPaneId = (await panes.nth(1).getAttribute('data-pane-id'))!;
	const exitedTerminal = terminalsSplit.find((terminal) => terminal.pane_id === secondPaneId)!;
	let reconnectsAfterExit = 0;
	page.on('websocket', (socket) => {
		if (socket.url().includes(exitedTerminal.terminal_id)) reconnectsAfterExit++;
	});
	await panes.nth(1).click();
	await expect(panes.nth(1).locator('[class*="xterm-cursor"]')).toHaveCount(1);
	await page.keyboard.type('exit 3');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('code-pane-exited')).toHaveText('Exited (3)');
	await expect(panes).toHaveCount(2);
	await expect(page.getByTestId('code-pane-close').nth(1)).toHaveCSS('opacity', '1');
	await expect(panes.nth(1).locator('[class*="xterm-cursor"]')).toHaveCount(0);
	await page.screenshot({
		path: test.info().outputPath('code-exited-nonzero.png'),
		animations: 'disabled'
	});
	await page.waitForTimeout(2000);
	expect(reconnectsAfterExit).toBe(0);
	await page.reload();
	await expect(panes).toHaveCount(2);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await expect(panes.nth(1)).toHaveAttribute('data-terminal-ready', 'true');
	await expect(page.getByTestId('code-pane-exited')).toHaveCount(0);
	const terminalsAfter = await running();
	expect(terminalsAfter).toHaveLength(3);
	const byPane = (list: typeof terminalsAfter, paneId: string) =>
		list.find((terminal) => terminal.pane_id === paneId)!.terminal_id;
	const firstPaneId = (await panes.first().getAttribute('data-pane-id'))!;
	expect(byPane(terminalsAfter, firstPaneId)).toBe(byPane(terminalsBefore, firstPaneId));
	expect(byPane(terminalsAfter, secondPaneId)).not.toBe(exitedTerminal.terminal_id);
	await expect(panes.nth(1)).toContainText(basename(projectFolder));
	await panes.nth(1).click();
	await page.keyboard.type('echo right-pane-$((6*7)) && touch .verify-reload');
	await page.keyboard.press('Enter');
	await expect(panes.nth(1)).toContainText('right-pane-42');
	await expect
		.poll(() =>
			access(resolve(projectFolder, '.verify-reload')).then(
				() => true,
				() => false
			)
		)
		.toBe(true);
	await page.screenshot({
		path: test.info().outputPath('code-reload.png'),
		animations: 'disabled'
	});
	await expect.poll(() => loneMarkerRows(panes.first())).toBe(0);
	await expect.poll(() => loneMarkerRows(panes.nth(1))).toBe(0);

	const firstTab = page.getByTestId('code-tab').first().getByRole('button').first();
	const secondTab = page.getByTestId('code-tab').nth(1).getByRole('button').first();
	await panes.first().click();
	await page.keyboard.type('sleep 1; exit 0');
	await page.keyboard.press('Enter');
	await secondTab.click();
	await expect.poll(async () => (await running()).length).toBe(2);
	await page.reload();
	await expect(page.getByTestId('code-tab')).toHaveCount(2);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await firstTab.click();
	await expect(panes).toHaveCount(1);
	await expect(page.getByTestId('code-pane-exited')).toHaveCount(0);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await expect.poll(async () => (await running()).length).toBe(2);

	await panes.first().click();
	await page.keyboard.type('exit');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('code-tab')).toHaveCount(1);
	await expect(panes).toHaveCount(1);
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	const greenPng = solidPng(0, 255, 0);
	const bluePng = solidPng(0, 0, 255);
	await writeFile(
		resolve(projectFolder, 'show-images.sh'),
		[
			"printf 'SIXEL\\n'",
			"printf '\\033P0;1;q\"1;1;24;24#1;2;100;0;0#1!24~-!24~-!24~-!24~\\033\\\\\\n'",
			"printf 'IIP\\n'",
			`printf '\\033]1337;File=inline=1;size=${greenPng.length}:${greenPng.toString('base64')}\\007\\n'`,
			"printf 'KITTY\\n'",
			`printf '\\033_Ga=T,f=100,i=1,q=2;${bluePng.toString('base64')}\\033\\\\\\n'`,
			"printf 'IMAGES-DONE\\n'"
		].join('\n') + '\n'
	);
	await panes.first().click();
	await page.keyboard.type('sh show-images.sh');
	await page.keyboard.press('Enter');
	await expect(panes.first().locator('.xterm-rows')).toContainText('IMAGES-DONE');
	await expect
		.poll(() => compositedColors(panes.first()))
		.toEqual({ red: true, green: true, blue: true });
	await page.screenshot({
		path: test.info().outputPath('code-terminal-images.png'),
		animations: 'disabled'
	});
	await page.reload();
	await expect(panes.first()).toHaveAttribute('data-terminal-ready', 'true');
	await expect
		.poll(() => compositedColors(panes.first()))
		.toEqual({ red: true, green: true, blue: true });

	await panes.first().click();
	await page.keyboard.type('exit');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('code-empty')).toBeVisible();
	await page.screenshot({
		path: test.info().outputPath('code-exited-last.png'),
		animations: 'disabled'
	});
	await page.reload();
	await expect(page.getByTestId('code-empty')).toBeVisible();
	await expect.poll(async () => (await running()).length).toBe(0);
});
