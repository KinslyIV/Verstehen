import { test as base, expect } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { execFile, spawn, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { copyFile, cp, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { createConnection, createServer, type Socket } from 'node:net';
import { tmpdir } from 'node:os';
import { dirname, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { promisify } from 'node:util';
import type { Entry } from '../src/lib/api/client';
import { fileURLToPath } from 'node:url';

const runFile = promisify(execFile);
const appDirectory = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const fakeAgentsDirectory = resolve(appDirectory, '../backend/tests/fixtures/fake_code_agents');
const fakeAgy = resolve(appDirectory, '../backend/tests/fixtures/fake_agy/fake_agy.py');
const fakeCodexProgram = resolve(
	appDirectory,
	'../backend/tests/fixtures/fake_codex/fake_codex.py'
);

/** Creating this file in the data directory completes the fake Codex's pending sign-in. */
export const codexLoginFile = 'codex-login-approved';

/** Writes a `codex` command that runs the fake with its own copy of the reply script. */
async function writeFakeCodex(script: string, dataDirectory: string): Promise<string> {
	const replies = resolve(dataDirectory, 'codex-replies.json');
	const wrapper = resolve(dataDirectory, 'fake-codex');
	await copyFile(resolve(appDirectory, script), replies);
	await writeFile(
		wrapper,
		`#!/bin/sh\nexec python3 '${fakeCodexProgram}' --fake-script '${replies}' --fake-login ok --fake-login-file '${resolve(dataDirectory, codexLoginFile)}' "$@"\n`,
		{ mode: 0o700 }
	);
	return wrapper;
}

/** Puts version-only `claude` and `codex` programs first on PATH so Settings never runs the host's. */
async function writeOfflineCli(dataDirectory: string): Promise<string> {
	const folder = resolve(dataDirectory, 'offline-cli');
	await mkdir(folder, { recursive: true });
	for (const [name, version] of [
		['claude', '2.1.327 (Claude Code)'],
		['codex', 'codex-cli 0.177.3']
	])
		await writeFile(resolve(folder, name), `#!/bin/sh\nprintf '%s\\n' '${version}'\n`, {
			mode: 0o700
		});
	return folder;
}

async function start(
	command: string,
	args: string[],
	env: NodeJS.ProcessEnv
): Promise<ChildProcess> {
	const child = spawn(command, args, { cwd: appDirectory, env, stdio: ['ignore', 'pipe', 'pipe'] });
	child.stderr?.on('data', (data) => process.stderr.write(data));
	await once(child, 'spawn');
	return child;
}

async function stop(child: ChildProcess): Promise<void> {
	if (child.exitCode !== null || child.signalCode !== null) return;
	const exited = once(child, 'exit');
	child.kill('SIGTERM');
	const timer = setTimeout(() => child.kill('SIGKILL'), 5000);
	try {
		await exited;
	} finally {
		clearTimeout(timer);
	}
}

async function handshake(child: ChildProcess): Promise<number> {
	if (!child.stdout) throw new Error('Sidecar stdout is missing');
	const lines = createInterface({ input: child.stdout });
	const timer = setTimeout(() => lines.close(), 15000);
	try {
		for await (const line of lines) {
			const { port } = JSON.parse(line);
			if (!Number.isInteger(port) || port < 1 || port > 65535)
				throw new Error(`Invalid sidecar handshake: ${line}`);
			return port;
		}
		throw new Error('Sidecar did not print its port handshake within 15 seconds');
	} finally {
		clearTimeout(timer);
		lines.close();
	}
}

class PreviewExitError extends Error {}

async function previewHandshake(child: ChildProcess): Promise<number> {
	if (!child.stdout) throw new Error('Vite preview stdout is missing');
	const lines = createInterface({ input: child.stdout });
	const timeout = new AbortController();
	const timer = setTimeout(() => {
		timeout.abort();
		lines.close();
	}, 15000);
	try {
		for await (const line of lines) {
			const match = /Local:\s+http:\/\/127\.0\.0\.1:(\d+)\/?/.exec(line);
			if (!match) continue;
			const port = Number(match[1]);
			if (!Number.isInteger(port) || port < 1 || port > 65535)
				throw new Error(`Invalid preview URL line: ${line}`);
			return port;
		}
		if (timeout.signal.aborted)
			throw new Error('Vite preview did not print its local URL within 15 seconds');
		if (child.exitCode === null && child.signalCode === null) {
			try {
				await once(child, 'exit', { signal: timeout.signal });
			} catch (error) {
				if (timeout.signal.aborted)
					throw new Error('Vite preview did not print its local URL within 15 seconds', {
						cause: error
					});
				throw error;
			}
		}
		throw new PreviewExitError(
			`Vite preview exited with ${child.exitCode ?? child.signalCode} before listening`
		);
	} finally {
		clearTimeout(timer);
		lines.close();
		child.stdout.resume();
	}
}

interface TcpForwarder {
	readonly port: number;
	pause(): void;
	pointTo(port: number): void;
	close(): Promise<void>;
}

/** Keep one stable listener so upstream port swaps or offline pauses preserve the bound port. */
async function createTcpForwarder(initialPort: number): Promise<TcpForwarder> {
	let targetPort: number | null = initialPort;
	const sockets = new Set<Socket>();
	const server = createServer((client) => {
		if (targetPort === null) {
			client.destroy();
			return;
		}
		const upstream = createConnection({ host: '127.0.0.1', port: targetPort });
		client.setNoDelay(true);
		upstream.setNoDelay(true);
		sockets.add(client);
		sockets.add(upstream);
		client.on('close', () => {
			sockets.delete(client);
			upstream.destroy();
		});
		upstream.on('close', (hadError) => {
			sockets.delete(upstream);
			if (hadError) client.destroy();
		});
		client.on('error', () => upstream.destroy());
		upstream.on('error', () => client.destroy());
		client.pipe(upstream);
		upstream.pipe(client);
	});
	server.listen(0, '127.0.0.1');
	await once(server, 'listening');
	const address = server.address();
	if (!address || typeof address === 'string') {
		await new Promise<void>((resolve) => server.close(() => resolve()));
		throw new Error('No free upstream forwarder port');
	}
	return {
		port: address.port,
		pause: () => {
			targetPort = null;
			for (const socket of sockets) socket.destroy();
			sockets.clear();
		},
		pointTo: (port) => {
			targetPort = port;
		},
		close: async () => {
			targetPort = null;
			for (const socket of sockets) socket.destroy();
			sockets.clear();
			await new Promise<void>((resolve, reject) =>
				server.close((error) => (error ? reject(error) : resolve()))
			);
		}
	};
}

const appendEntries = `
import asyncio
import json
import sys
from pathlib import Path
from verstehen.store.database import open_database
from verstehen.store.entries import ENTRY, EntriesStore

async def main():
    async with open_database(Path(sys.argv[1]) / "verstehen.db") as database:
        entries = [ENTRY.validate_python(entry) for entry in json.loads(Path(sys.argv[3]).read_text())]
        await EntriesStore(database).append(sys.argv[2], entries)

asyncio.run(main())
`;

const seedCodeDemosSource = `
import asyncio
import json
import sys
from pathlib import Path
from verstehen.store.code_demos import CodeDemosStore
from verstehen.store.database import open_database

async def main():
    spec = json.loads(Path(sys.argv[3]).read_text())
    async with open_database(Path(sys.argv[1]) / "verstehen.db") as database:
        store = CodeDemosStore(database)
        for demo in spec:
            await store.save(sys.argv[2], demo["title"], html=demo["html"], draft=None, draft_error=None, limit=50)

asyncio.run(main())
`;

const seedGraphSource = `
import asyncio
import json
import sys
from pathlib import Path
from verstehen.store.database import open_database
from verstehen.store.graph import GraphChain, GraphNode, GraphStore, NotesSource, ProvenancePoint, SourceFolder, timestamp

async def main():
    spec = json.loads(Path(sys.argv[2]).read_text())
    async with open_database(Path(sys.argv[1]) / "verstehen.db") as database:
        async with GraphStore(database).transaction() as ledger:
            for node in spec["nodes"]:
                ledger.nodes.append(GraphNode(id=node["id"], name=node["name"], statement=node["statement"], provenance=[ProvenancePoint(session_id=session, message_id=node.get("messageId", "") if session == node["session"] else "") for session in [node["session"], *node.get("also", [])]]))
            for chain in spec["chains"]:
                ledger.chains.append(GraphChain(id=chain["id"], premises=chain["premises"], conclusion=chain["conclusion"], provenance=[ProvenancePoint(session_id=chain["session"])]))
            for source in spec.get("sources", []):
                ledger.sources.append(NotesSource(id=source["id"], file_path=source["file_path"], imported_at=timestamp()))
            for folder in spec.get("folders", []):
                ledger.organization.folders.append(SourceFolder(id=folder["id"], name=folder["name"], parent_id=folder.get("parent_id"), created_at=timestamp(), instructions=folder.get("instructions")))

asyncio.run(main())
`;

/** POSTs the app itself aborts: a superseded model refresh and a stopped note edit. */
const abortablePosts = ['/api/models/refresh', '/api/files/notes/edit', '/api/sessions/focus'];

const pluginFixtures = resolve(appDirectory, '../backend/tests/fixtures/plugins');

export const learnHarnessFixture = resolve(
	appDirectory,
	'../backend/tests/fixtures/learnharness/basic'
);

async function mintAdminToken(dataDirectory: string): Promise<string> {
	const { stdout } = await runFile(
		resolve(appDirectory, '../backend/.venv/bin/verstehen'),
		['mint-token', 'verify-admin'],
		{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
	);
	return JSON.parse(stdout).token;
}

export interface GraphSeed {
	nodes: {
		id: string;
		name: string;
		statement: string;
		session: string;
		also?: string[];
		/** The teacher message in `session` that taught the idea. */
		messageId?: string;
	}[];
	chains: { id: string; premises: string[]; conclusion: string; session: string }[];
	sources?: { id: string; file_path: string }[];
	folders?: { id: string; name: string; parent_id?: string | null; instructions?: string | null }[];
}

interface SharedPreview {
	readonly previewPort: number;
	readonly upstream: TcpForwarder;
	close(): Promise<void>;
}

interface PreviewPool {
	acquire(client: 'sidecar' | 'remote'): Promise<SharedPreview>;
}

async function launchSharedPreview(client: 'sidecar' | 'remote'): Promise<SharedPreview> {
	const upstream = await createTcpForwarder(0);
	upstream.pause();
	const previewEnv: NodeJS.ProcessEnv = {
		...Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('VERSTEHEN_'))),
		VERSTEHEN_PORT: String(upstream.port),
		NO_COLOR: '1',
		...(client === 'remote'
			? { PUBLIC_VERSTEHEN_CLIENT: 'remote', PUBLIC_VERSTEHEN_EXTRA_HOSTS: '127.0.0.1' }
			: {})
	};
	delete previewEnv.FORCE_COLOR;
	const args = ['node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', '0'];
	for (let attempt = 1; ; attempt++) {
		const child = await start(process.execPath, args, previewEnv);
		try {
			const previewPort = await previewHandshake(child);
			return {
				previewPort,
				upstream,
				close: async () => {
					await upstream.close();
					await stop(child);
				}
			};
		} catch (error) {
			await stop(child);
			if (!(error instanceof PreviewExitError) || attempt >= 5) {
				await upstream.close();
				throw error;
			}
		}
	}
}

export const test = base.extend<
	{
		script: string;
		/** Fixture plugins copied into the data directory. */
		plugins: string[];
		pluginsEnabled: boolean;
		dataDirectory: string;
		/** What the fake native folder picker returns: the project folder, a cancel, or no fake. */
		fakeFolderPicker: 'temp' | 'cancel' | 'none';
		/** What the fake native file picker returns: `pickedFile`, a cancel, or no fake. */
		fakeFilePicker: 'temp' | 'cancel' | 'none';
		/** What the fake native note dialogs return: `pickedNote`, a cancel, or no fake. */
		fakeNotePicker: 'temp' | 'cancel' | 'none';
		/** Puts fake `claude`, `codex`, and `pi` programs first on the backend's PATH (see fake_code_agents). */
		fakeAgents: boolean;
		isolatedAgentHome: boolean;
		/** Offers the scripted stand-in for `agy` (fake_agy) as the Antigravity account. */
		fakeAntigravity: boolean;
		/** Offers the scripted stand-in for `codex` (fake_codex) with this reply script, or no fake. */
		fakeCodex: string;
		/** Adds the repo's small ligature test font to the fonts the backend lists and serves. */
		ligatureTestFont: boolean;
		/** A real folder inside the data directory for Code sessions. */
		projectFolder: string;
		/** A real file inside the data directory, outside `projectFolder`. */
		pickedFile: string;
		/** A note path in a `notes` folder of the data directory; the folder exists, the file not yet. */
		pickedNote: string;
		/** The token the backend requires in the cookie before it serves Code sessions. */
		verifyToken: string;
		verifyCookie: void;
		appendEntries: (sessionId: string, entries: Entry[]) => Promise<void>;
		seedGraph: (seed: GraphSeed) => Promise<void>;
		/** Saves demos that already passed their check in a Code session, the first the oldest. */
		seedCodeDemos: (sessionId: string, demos: { title: string; html: string }[]) => Promise<void>;
		expectedStatuses: number[];
		/** The flow goes offline on purpose, so refused requests are not browser errors. */
		goesOffline: boolean;
		client: 'sidecar' | 'remote';
		serverAdmin: { token: string };
		sidecarControl: { restart: () => Promise<void> };
		restartSidecar: () => Promise<void>;
		networkControl: { setOffline: (offline: boolean) => void };
		setOffline: (offline: boolean) => Promise<void>;
		browserErrors: void;
	},
	{ previewPool: PreviewPool }
>({
	previewPool: [
		async ({ browserName }, use) => {
			void browserName;
			const instances = new Map<'sidecar' | 'remote', SharedPreview>();
			try {
				await use({
					acquire: async (client) => {
						let shared = instances.get(client);
						if (!shared) {
							shared = await launchSharedPreview(client);
							instances.set(client, shared);
						}
						return shared;
					}
				});
			} finally {
				await Promise.all([...instances.values()].map((item) => item.close()));
			}
		},
		{ scope: 'worker' }
	],
	script: ['', { option: true }],
	plugins: [[], { option: true }],
	pluginsEnabled: [false, { option: true }],
	expectedStatuses: [[], { option: true }],
	fakeFolderPicker: ['none', { option: true }],
	fakeFilePicker: ['none', { option: true }],
	fakeNotePicker: ['none', { option: true }],
	fakeAgents: [false, { option: true }],
	isolatedAgentHome: [false, { option: true }],
	fakeAntigravity: [false, { option: true }],
	fakeCodex: ['', { option: true }],
	ligatureTestFont: [false, { option: true }],
	goesOffline: [false, { option: true }],
	client: ['sidecar', { option: true }],
	serverAdmin: async ({ client, dataDirectory }, use) => {
		await use({ token: client === 'remote' ? await mintAdminToken(dataDirectory) : '' });
	},
	sidecarControl: async ({ dataDirectory }, use) => {
		await use({
			restart: async () => {
				throw new Error(`Sidecar is not started for ${dataDirectory}`);
			}
		});
	},
	restartSidecar: async ({ baseURL, sidecarControl }, use) => {
		if (!baseURL) throw new Error('Preview is not started');
		await use(() => sidecarControl.restart());
	},
	networkControl: async ({ goesOffline }, use) => {
		await use({
			setOffline: () => {
				throw new Error(
					goesOffline ? 'Preview is not started' : 'setOffline requires goesOffline: true'
				);
			}
		});
	},
	setOffline: async ({ baseURL, context, networkControl }, use) => {
		if (!baseURL) throw new Error('Preview is not started');
		await use(async (offline) => {
			if (offline) {
				await context.setOffline(true);
				networkControl.setOffline(true);
			} else {
				networkControl.setOffline(false);
				await context.setOffline(false);
			}
		});
	},
	dataDirectory: async ({ script, plugins }, use) => {
		if (!script) throw new Error('Declare a fake-model script with test.use({ script: ... })');
		const directory = await mkdtemp(resolve(tmpdir(), 'verstehen-verify-'));
		try {
			for (const name of plugins)
				await cp(resolve(pluginFixtures, name), resolve(directory, 'plugins', name), {
					recursive: true
				});
			await use(directory);
		} finally {
			await rm(directory, { recursive: true, force: true });
		}
	},
	verifyToken: [randomBytes(32).toString('hex'), { option: true }],
	verifyCookie: [
		async ({ context, baseURL, verifyToken }, use) => {
			await context.addCookies([{ name: 'verstehen_token', value: verifyToken, url: baseURL! }]);
			await use();
		},
		{ auto: true }
	],
	projectFolder: async ({ dataDirectory }, use) => {
		const folder = resolve(dataDirectory, 'project');
		await mkdir(folder);
		await use(folder);
	},
	pickedFile: async ({ dataDirectory }, use) => {
		await use(resolve(dataDirectory, 'standalone.md'));
	},
	pickedNote: async ({ dataDirectory }, use) => {
		await mkdir(resolve(dataDirectory, 'notes'));
		await use(resolve(dataDirectory, 'notes', 'lecture-notes.md'));
	},
	appendEntries: async ({ dataDirectory }, use) => {
		await use(async (sessionId, entries) => {
			const file = resolve(dataDirectory, 'append-entries.json');
			await writeFile(file, JSON.stringify(entries));
			await runFile(
				resolve(appDirectory, '../backend/.venv/bin/python'),
				['-c', appendEntries, dataDirectory, sessionId, file],
				{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
			);
		});
	},
	seedCodeDemos: async ({ dataDirectory }, use) => {
		await use(async (sessionId, demos) => {
			const file = resolve(dataDirectory, 'seed-code-demos.json');
			await writeFile(file, JSON.stringify(demos));
			await runFile(
				resolve(appDirectory, '../backend/.venv/bin/python'),
				['-c', seedCodeDemosSource, dataDirectory, sessionId, file],
				{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
			);
		});
	},
	seedGraph: async ({ dataDirectory }, use) => {
		await use(async (seed) => {
			const file = resolve(dataDirectory, 'seed-graph.json');
			await writeFile(file, JSON.stringify(seed));
			await runFile(
				resolve(appDirectory, '../backend/.venv/bin/python'),
				['-c', seedGraphSource, dataDirectory, file],
				{ env: { ...process.env, VERSTEHEN_DATA_DIR: dataDirectory } }
			);
		});
	},
	baseURL: async (
		{
			script,
			plugins,
			pluginsEnabled,
			client,
			goesOffline,
			playwright,
			previewPool,
			dataDirectory,
			fakeFolderPicker,
			fakeFilePicker,
			pickedFile,
			fakeNotePicker,
			pickedNote,
			fakeAgents,
			isolatedAgentHome,
			fakeAntigravity,
			fakeCodex,
			ligatureTestFont,
			projectFolder,
			verifyToken,
			sidecarControl,
			networkControl,
			serverAdmin
		},
		use
	) => {
		const env = Object.fromEntries(
			Object.entries(process.env).filter(([key]) => !key.startsWith('VERSTEHEN_'))
		);
		Object.assign(env, {
			VERSTEHEN_DATA_DIR: dataDirectory,
			VERSTEHEN_PORT: '0',
			VERSTEHEN_VERIFY_TOKEN: verifyToken,
			...(pluginsEnabled || plugins.length ? { VERSTEHEN_PLUGINS: '1' } : {}),
			...(fakeFolderPicker === 'none'
				? {}
				: { VERSTEHEN_FAKE_FOLDER_PICKER: fakeFolderPicker === 'temp' ? projectFolder : '' }),
			...(fakeFilePicker === 'none'
				? {}
				: { VERSTEHEN_FAKE_FILE_PICKER: fakeFilePicker === 'temp' ? pickedFile : '' }),
			...(fakeNotePicker === 'none'
				? {}
				: { VERSTEHEN_FAKE_NOTE_PICKER: fakeNotePicker === 'temp' ? pickedNote : '' }),
			...(script === 'none' ? {} : { VERSTEHEN_FAKE_MODEL_SCRIPT: resolve(appDirectory, script) }),
			...(fakeAntigravity ? { VERSTEHEN_AGY_COMMAND: fakeAgy } : {}),
			...(fakeCodex
				? { VERSTEHEN_CODEX_COMMAND: await writeFakeCodex(fakeCodex, dataDirectory) }
				: {})
		});
		if (fakeAntigravity || fakeCodex)
			env.PATH = `${await writeOfflineCli(dataDirectory)}:${env.PATH ?? ''}`;
		if (fakeAgents) {
			env.PATH = `${fakeAgentsDirectory}:${env.PATH ?? ''}`;
			env.CODEX_HOME = resolve(dataDirectory, 'codex-home');
		}
		if (isolatedAgentHome) {
			const home = resolve(dataDirectory, 'agent-home');
			await mkdir(home, { recursive: true });
			Object.assign(env, {
				HOME: home,
				XDG_CONFIG_HOME: resolve(home, '.config'),
				XDG_DATA_HOME: resolve(home, '.local/share'),
				CODEX_HOME: resolve(home, '.codex'),
				CLAUDE_CONFIG_DIR: resolve(home, '.claude'),
				PI_CONFIG_DIR: resolve(home, '.omp')
			});
			delete env.PI_CODING_AGENT_DIR;
			delete env.OMP_PROFILE;
			delete env.PI_PROFILE;
		}
		const zshConfig = resolve(dataDirectory, 'zsh');
		await mkdir(zshConfig, { recursive: true });
		await writeFile(resolve(zshConfig, '.zshenv'), 'skip_global_compinit=1\n');
		await writeFile(resolve(zshConfig, '.zshrc'), "PROMPT='%1~ %# '\n");
		env.ZDOTDIR = zshConfig;
		if (ligatureTestFont) {
			const fontsConfig = resolve(dataDirectory, 'fonts.conf');
			await writeFile(
				fontsConfig,
				`<?xml version="1.0"?><fontconfig><include>/etc/fonts/fonts.conf</include><dir>${resolve(appDirectory, 'src/lib/code/fixtures')}</dir><cachedir>${resolve(dataDirectory, 'fontconfig-cache')}</cachedir></fontconfig>`
			);
			env.FONTCONFIG_FILE = fontsConfig;
		}
		const remote = client === 'remote';
		const sidecarArguments = remote ? ['--server', '--port', '0'] : [];
		const children: ChildProcess[] = [];
		let sharedPreview: SharedPreview | undefined;
		let browserForwarder: TcpForwarder | undefined;
		try {
			const [sidecar, preview] = await Promise.all([
				start(resolve(appDirectory, '../backend/.venv/bin/verstehen'), sidecarArguments, env),
				previewPool.acquire(client)
			]);
			sharedPreview = preview;
			let activeSidecar = sidecar;
			children.push(activeSidecar);
			const port = await handshake(activeSidecar);
			sharedPreview.upstream.pointTo(port);
			let browserPort = sharedPreview.previewPort;
			if (goesOffline) {
				browserForwarder = await createTcpForwarder(sharedPreview.previewPort);
				browserPort = browserForwarder.port;
				const previewPort = sharedPreview.previewPort;
				networkControl.setOffline = (offline) => {
					if (offline) browserForwarder?.pause();
					else browserForwarder?.pointTo(previewPort);
				};
			}
			const url = `http://127.0.0.1:${browserPort}`;
			sidecarControl.restart = async () => {
				sharedPreview?.upstream.pause();
				await stop(activeSidecar);
				activeSidecar = await start(
					resolve(appDirectory, '../backend/.venv/bin/verstehen'),
					sidecarArguments,
					env
				);
				children.push(activeSidecar);
				sharedPreview?.upstream.pointTo(await handshake(activeSidecar));
			};
			if (script !== 'none') {
				const api = await playwright.request.newContext({ baseURL: url });
				try {
					const response = await api.put('/api/settings', {
						headers: remote ? { authorization: `Bearer ${serverAdmin.token}` } : {},
						data: {
							models: {
								strong: { account: 'fake', model: 'fake' },
								cheap: { account: 'fake', model: 'fake-title' },
								vision: { account: 'fake', model: 'fake' }
							}
						}
					});
					expect(response.ok()).toBe(true);
				} finally {
					await api.dispose();
				}
			}
			await use(url);
		} finally {
			await browserForwarder?.close();
			sharedPreview?.upstream.pause();
			await Promise.all(children.map(stop));
		}
	},
	browserErrors: [
		async ({ page, expectedStatuses, goesOffline }, use, testInfo) => {
			const errors: string[] = [];
			const offlineError = (text: string) =>
				/ERR_(INTERNET_DISCONNECTED|INCOMPLETE_CHUNKED_ENCODING|CONNECTION_RESET|EMPTY_RESPONSE)/.test(
					text
				);
			page.on('console', (message) => {
				if (
					message.type() === 'error' &&
					!(goesOffline && offlineError(message.text())) &&
					!expectedStatuses.some((status) =>
						message
							.text()
							.startsWith(
								`Failed to load resource: the server responded with a status of ${status} (`
							)
					)
				)
					errors.push(`Console error: ${message.text()}`);
			});
			page.on('pageerror', (error) => errors.push(`Uncaught page error: ${error.message}`));
			page.on(
				'requestfailed',
				(request) =>
					!(goesOffline && offlineError(request.failure()?.errorText ?? '')) &&
					!(
						request.failure()?.errorText.includes('ERR_ABORTED') &&
						(request.method() === 'GET' ||
							(request.method() === 'POST' &&
								abortablePosts.includes(new URL(request.url()).pathname)))
					) &&
					errors.push(
						`Failed request: ${request.method()} ${request.url()}: ${request.failure()?.errorText}`
					)
			);
			try {
				await use();
			} finally {
				if (!page.isClosed()) {
					const path = testInfo.outputPath('screenshot.png');
					await page.screenshot({ path, fullPage: true, animations: 'disabled' });
					await testInfo.attach('final-page', { path, contentType: 'image/png' });
				}
				expect(errors, 'Browser errors must be fixed').toEqual([]);
			}
		},
		{ auto: true }
	]
});

export { expect };
