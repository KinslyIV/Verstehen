import { afterEach, expect, test, vi } from 'vitest';

const mcpModule = import.meta.glob<{
	activate: (ctx: unknown) => void;
}>('../../../../backend/src/verstehen/core_plugins/mcp-servers/dist/main.js');
const mcpStyles = import.meta.glob<string>(
	'../../../../backend/src/verstehen/core_plugins/mcp-servers/dist/styles.css',
	{ query: '?raw', import: 'default' }
);

const { activate } = await Object.values(mcpModule)[0]();
const stylesText = await Object.values(mcpStyles)[0]();

type SavedServer = {
	id: string;
	name: string;
	command: string;
	args: string[];
	env: Record<string, string>;
	tools: { name: string; description: string }[];
	selections: Record<string, string[]>;
};

afterEach(() => {
	vi.restoreAllMocks();
	document.body.replaceChildren();
	document.head.querySelector('style[data-mcp-test]')?.remove();
});

async function flush() {
	await new Promise((resolve) => setTimeout(resolve, 0));
}

function setup(
	initial: {
		servers?: Record<string, SavedServer>;
		testConnection?: (input: unknown) => Promise<unknown>;
		saveServer?: (input: unknown) => Promise<unknown>;
		removeServer?: (id: string) => Promise<unknown>;
	} = {}
) {
	const style = document.createElement('style');
	style.dataset.mcpTest = '1';
	style.textContent = stylesText;
	document.head.append(style);

	const backend = {
		get_servers: vi.fn(async () => structuredClone(initial.servers ?? {})),
		test_connection: vi.fn(initial.testConnection ?? (async () => ({ tools: [] }))),
		save_server: vi.fn(
			initial.saveServer ??
				(async (payload: unknown) => {
					const { id, server } = payload as { id: string | null; server: Record<string, unknown> };
					return { server: { id: id ?? 'saved_1', ...server } };
				})
		),
		remove_server: vi.fn(initial.removeServer ?? (async () => ({})))
	};

	let settingsMount: ((container: HTMLElement, signal: AbortSignal) => void) | undefined;
	activate({
		backend,
		registerSettings(spec: { mount: (container: HTMLElement, signal: AbortSignal) => void }) {
			settingsMount = spec.mount;
		}
	});

	const root = document.body.appendChild(document.createElement('div'));
	const abort = new AbortController();
	settingsMount!(root, abort.signal);
	return { root, backend, abort };
}

function setField(element: HTMLInputElement | HTMLTextAreaElement, value: string) {
	element.value = value;
	element.dispatchEvent(new Event('input', { bubbles: true }));
}

test('parses shell commands with quotes and README mcpServers JSON with auto-fill', async () => {
	const { root, backend } = setup({
		testConnection: async () => ({
			tools: [{ name: 'read_file', description: 'Read a file from disk.' }]
		})
	});
	await flush();

	expect(root.querySelector('select')).toBeNull();

	const nameInput = root.querySelector<HTMLInputElement>('input[name="name"]')!;
	const launchInput = root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!;
	const preview = root.querySelector<HTMLElement>('[data-preview]')!;
	const testBtn = root.querySelector<HTMLButtonElement>('[data-test]')!;

	setField(
		launchInput,
		'npx -y @modelcontextprotocol/server-filesystem "/home/user/My Docs" --mode=\'read only\''
	);
	expect(preview.hidden).toBe(false);
	expect(preview.textContent).toContain('Command');
	expect(preview.textContent).toContain('npx · 4 args');

	testBtn.click();
	await flush();
	expect(backend.test_connection).toHaveBeenLastCalledWith({
		command: 'npx',
		args: [
			'-y',
			'@modelcontextprotocol/server-filesystem',
			'/home/user/My Docs',
			'--mode=read only'
		],
		env: {}
	});

	// Invalid JSON shows inline error.
	setField(launchInput, '{"mcpServers": {');
	expect(preview.textContent).toContain('JSON error');

	// Valid README mcpServers JSON auto-fills name and env rows.
	setField(
		launchInput,
		JSON.stringify({
			mcpServers: {
				zotero: {
					command: 'uvx',
					args: ['zotero-mcp', '--local'],
					env: { ZOTERO_LOCAL: 'true', ZOTERO_KEY: 'secret' }
				}
			}
		})
	);
	expect(preview.textContent).toContain('JSON detected');
	expect(preview.textContent).toContain('uvx · 2 args');
	expect(nameInput.value).toBe('zotero');
	expect(root.querySelector('[data-env-count]')?.textContent).toBe('2');

	testBtn.click();
	await flush();
	expect(backend.test_connection).toHaveBeenLastCalledWith({
		command: 'uvx',
		args: ['zotero-mcp', '--local'],
		env: { ZOTERO_LOCAL: 'true', ZOTERO_KEY: 'secret' }
	});
});

test('adds and removes key/value environment variable rows and formats saved servers', async () => {
	const { root, backend } = setup({
		servers: {
			srv_1: {
				id: 'srv_1',
				name: 'Docs',
				command: '/usr/bin/mcp-docs',
				args: ['--dir', '/tmp/my docs'],
				env: { DOCS_TOKEN: 'abc' },
				tools: [{ name: 'search', description: 'Search docs' }],
				selections: { chat: ['search'] }
			}
		},
		testConnection: async () => ({
			tools: [{ name: 'search', description: 'Search docs' }]
		})
	});
	await flush();

	const launchInput = root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!;
	expect(launchInput.value).toBe("/usr/bin/mcp-docs --dir '/tmp/my docs'");
	expect(root.querySelector('[data-env-count]')?.textContent).toBe('1');

	const addEnvBtn = root.querySelector<HTMLButtonElement>('[data-add-env]')!;
	addEnvBtn.click();
	const keyInputs = root.querySelectorAll<HTMLInputElement>('.mcp-env-key');
	const valInputs = root.querySelectorAll<HTMLInputElement>('.mcp-env-value');
	expect(keyInputs).toHaveLength(2);
	setField(keyInputs[1], 'EXTRA_FLAG');
	setField(valInputs[1], '1');
	expect(root.querySelector('[data-env-count]')?.textContent).toBe('2');

	// Remove the first row.
	root.querySelectorAll<HTMLButtonElement>('.mcp-env-remove')[0].click();
	expect(root.querySelectorAll('.mcp-env-row')).toHaveLength(1);
	expect(root.querySelector('[data-env-count]')?.textContent).toBe('1');

	root.querySelector<HTMLButtonElement>('[data-test]')!.click();
	await flush();
	expect(backend.test_connection).toHaveBeenLastCalledWith({
		command: '/usr/bin/mcp-docs',
		args: ['--dir', '/tmp/my docs'],
		env: { EXTRA_FLAG: '1' }
	});
});

test('shows real error message and collapsible stderr output on failed connection', async () => {
	const { root } = setup({
		testConnection: async () => ({
			error: 'Fatal: Missing ZOTERO_API_KEY',
			details: 'Booting server...\nFatal: Missing ZOTERO_API_KEY'
		})
	});
	await flush();

	setField(root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!, 'zotero-mcp');
	root.querySelector<HTMLButtonElement>('[data-test]')!.click();
	await flush();

	const badge = root.querySelector<HTMLElement>('[data-connection-badge]')!;
	const alert = root.querySelector<HTMLElement>('[data-connection-error]')!;
	const stderrDetails = root.querySelector<HTMLDetailsElement>('[data-stderr-details]')!;
	const stderrPre = root.querySelector<HTMLElement>('[data-stderr-pre]')!;

	expect(badge.textContent).toBe('Connection failed');
	expect(alert.hidden).toBe(false);
	expect(alert.textContent).toContain('Fatal: Missing ZOTERO_API_KEY');
	expect(stderrDetails.hidden).toBe(false);
	expect(stderrDetails.open).toBe(false);
	expect(stderrPre.textContent).toContain('Booting server...');
});

test('manages 4-column agent matrix, indeterminate headers, zero-tools warning, and long descriptions', async () => {
	const longDesc =
		'Searches the full local library across titles, abstracts, annotations, tags, and extracted PDF text, returning ranked citations with excerpts and identifiers for follow-up queries.';
	const { root } = setup({
		testConnection: async () => ({
			tools: [
				{ name: 'search_library', description: longDesc },
				{ name: 'get_item', description: 'Fetch one item.' }
			]
		})
	});
	await flush();

	setField(root.querySelector<HTMLInputElement>('input[name="name"]')!, 'Library');
	setField(root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!, 'library-mcp');
	root.querySelector<HTMLButtonElement>('[data-test]')!.click();
	await flush();

	const zeroWarning = root.querySelector<HTMLElement>('[data-zero-warning]')!;
	const summary = root.querySelector<HTMLElement>('[data-agent-summary]')!;
	expect(zeroWarning.hidden).toBe(false);
	expect(zeroWarning.textContent).toContain('No tools are selected for any agent');
	expect(summary.textContent).toBe('Prober 0 · Teacher 0 · Practice 0 · Chat 0');

	// Long tool description is clamped with title tooltip and More/Less toggle.
	const descEls = root.querySelectorAll<HTMLElement>('.mcp-tool-desc');
	const longDescEl = descEls[0];
	const toggleBtn = root.querySelectorAll<HTMLButtonElement>('.mcp-desc-toggle')[0];
	expect(longDescEl.title).toBe(longDesc);
	expect(longDescEl.classList.contains('mcp-tool-desc-expanded')).toBe(false);
	expect(toggleBtn.hidden).toBe(false);
	expect(toggleBtn.textContent).toBe('More');
	expect(toggleBtn.getAttribute('aria-expanded')).toBe('false');

	toggleBtn.click();
	expect(longDescEl.classList.contains('mcp-tool-desc-expanded')).toBe(true);
	expect(toggleBtn.textContent).toBe('Less');
	expect(toggleBtn.getAttribute('aria-expanded')).toBe('true');

	toggleBtn.click();
	expect(longDescEl.classList.contains('mcp-tool-desc-expanded')).toBe(false);
	expect(toggleBtn.textContent).toBe('More');

	// Tick one tool for Teacher -> indeterminate header, count 1/2, warning hides.
	const teacherFirst = root.querySelector<HTMLInputElement>(
		'input[data-agent="teacher"][data-tool="search_library"]'
	)!;
	const teacherAll = root.querySelector<HTMLInputElement>('input[data-agent-all="teacher"]')!;
	teacherFirst.click();
	expect(zeroWarning.hidden).toBe(true);
	expect(teacherAll.indeterminate).toBe(true);
	expect(teacherAll.checked).toBe(false);
	expect(root.querySelector('[data-agent-count="teacher"]')?.textContent).toBe('1/2');
	expect(summary.textContent).toBe('Prober 0 · Teacher 1 · Practice 0 · Chat 0');

	// Column header select-all for Chat -> checks all 2/2.
	const chatAll = root.querySelector<HTMLInputElement>('input[data-agent-all="chat"]')!;
	chatAll.click();
	expect(chatAll.checked).toBe(true);
	expect(chatAll.indeterminate).toBe(false);
	expect(root.querySelector('[data-agent-count="chat"]')?.textContent).toBe('2/2');
	expect(summary.textContent).toBe('Prober 0 · Teacher 1 · Practice 0 · Chat 2');

	// Uncheck all via headers -> zero-tools warning reappears.
	teacherAll.click();
	teacherAll.click();
	chatAll.click();
	expect(root.querySelector('[data-agent-count="teacher"]')?.textContent).toBe('0/2');
	expect(root.querySelector('[data-agent-count="chat"]')?.textContent).toBe('0/2');
	expect(zeroWarning.hidden).toBe(false);
});

test('handles multi-line backslash continuations in shell commands', async () => {
	const { root, backend } = setup({
		testConnection: async () => ({ tools: [{ name: 'ping', description: 'Ping.' }] })
	});
	await flush();

	const launchInput = root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!;
	setField(
		launchInput,
		'npx \\\n  -y @modelcontextprotocol/server-filesystem \\\r\n  "/home/user/My \\\nDocs"'
	);

	root.querySelector<HTMLButtonElement>('[data-test]')!.click();
	await flush();

	expect(backend.test_connection).toHaveBeenLastCalledWith({
		command: 'npx',
		args: ['-y', '@modelcontextprotocol/server-filesystem', '/home/user/My Docs'],
		env: {}
	});
});

test('preserves edited, added, and deleted env rows when editing pasted JSON', async () => {
	const { root, backend } = setup({
		testConnection: async () => ({ tools: [{ name: 'search', description: 'Search.' }] })
	});
	await flush();

	const launchInput = root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!;
	const baseConfig = {
		mcpServers: {
			zotero: {
				command: 'uvx',
				args: ['zotero-mcp'],
				env: { ZOTERO_API_KEY: 'placeholder', ZOTERO_LOCAL: 'true' }
			}
		}
	};
	setField(launchInput, JSON.stringify(baseConfig));

	// Edit first auto-filled env value, delete second, and add a manual row.
	const valInputs = root.querySelectorAll<HTMLInputElement>('.mcp-env-value');
	setField(valInputs[0], 'my-real-secret');
	root.querySelectorAll<HTMLButtonElement>('.mcp-env-remove')[1].click();
	root.querySelector<HTMLButtonElement>('[data-add-env]')!.click();
	const keyInputs = root.querySelectorAll<HTMLInputElement>('.mcp-env-key');
	const updatedVals = root.querySelectorAll<HTMLInputElement>('.mcp-env-value');
	setField(keyInputs[1], 'CUSTOM_FLAG');
	setField(updatedVals[1], 'yes');

	// Edit JSON args while keeping env identical -> user edits stay intact.
	const editedArgsConfig = structuredClone(baseConfig);
	editedArgsConfig.mcpServers.zotero.args.push('--verbose');
	setField(launchInput, JSON.stringify(editedArgsConfig));

	root.querySelector<HTMLButtonElement>('[data-test]')!.click();
	await flush();

	expect(backend.test_connection).toHaveBeenLastCalledWith({
		command: 'uvx',
		args: ['zotero-mcp', '--verbose'],
		env: { ZOTERO_API_KEY: 'my-real-secret', CUSTOM_FLAG: 'yes' }
	});
});

test('parses partial README JSON snippets and shows multi-server count in preview', async () => {
	const { root, backend } = setup({
		testConnection: async () => ({ tools: [{ name: 'search', description: 'Search.' }] })
	});
	await flush();

	const nameInput = root.querySelector<HTMLInputElement>('input[name="name"]')!;
	const launchInput = root.querySelector<HTMLTextAreaElement>('textarea[name="launch"]')!;
	const preview = root.querySelector<HTMLElement>('[data-preview]')!;

	setField(launchInput, '"zotero": { "command": "uvx", "args": ["zotero-mcp"] },');
	expect(nameInput.value).toBe('zotero');
	expect(preview.textContent).toContain('JSON detected');
	expect(preview.textContent).toContain('uvx · 1 arg');

	root.querySelector<HTMLButtonElement>('[data-test]')!.click();
	await flush();
	expect(backend.test_connection).toHaveBeenLastCalledWith({
		command: 'uvx',
		args: ['zotero-mcp'],
		env: {}
	});

	setField(
		launchInput,
		JSON.stringify({
			mcpServers: {
				first: { command: 'npx', args: ['-y', 'server-a'] },
				second: { command: 'npx', args: ['-y', 'server-b'] }
			}
		})
	);
	expect(preview.textContent).toContain('first (1 of 2) · npx · 2 args');
});
