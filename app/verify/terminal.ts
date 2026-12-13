import { expect, type Locator } from '@playwright/test';

/** Rows of the pane that hold only zsh's "%" partial-line marker; none once widths agree. */
export async function loneMarkerRows(pane: Locator): Promise<number> {
	const rows = await pane
		.locator('.xterm-rows > div')
		.evaluateAll((elements) => elements.map((row) => (row.textContent ?? '').trim()));
	return rows.filter((text) => text === '%').length;
}

/** Wait for the shell's prompt, so typed text is not echoed ahead of it. */
export async function expectPrompt(pane: Locator, folderName: string | RegExp) {
	await expect(pane).toHaveAttribute('data-terminal-ready', 'true');
	await expect(pane).toContainText(folderName);
}
