const agents = [
	['prober', 'Prober'],
	['teacher', 'Teacher'],
	['practice', 'Practice'],
	['chat', 'Chat']
];

const LONG_DESCRIPTION_CHARS = 110;

function blankServer() {
	return {
		name: '',
		command: '',
		args: [],
		env: {},
		tools: [],
		selections: {}
	};
}

function tokenizeShell(input) {
	const tokens = [];
	let current = '';
	let started = false;
	let quote = null;
	for (let i = 0; i < input.length; i += 1) {
		const ch = input[i];
		if (quote === "'") {
			if (ch === "'") quote = null;
			else current += ch;
			continue;
		}
		if (quote === '"') {
			if (ch === '"') {
				quote = null;
			} else if (ch === '\\' && i + 1 < input.length) {
				if (input[i + 1] === '\n') {
					i += 1;
				} else if (input[i + 1] === '\r' && input[i + 2] === '\n') {
					i += 2;
				} else if ('"\\$`'.includes(input[i + 1])) {
					i += 1;
					current += input[i];
				} else {
					current += ch;
				}
			} else {
				current += ch;
			}
			continue;
		}
		if (/\s/.test(ch)) {
			if (started) {
				tokens.push(current);
				current = '';
				started = false;
			}
			continue;
		}
		if (ch === "'" || ch === '"') {
			quote = ch;
			started = true;
			continue;
		}
		if (ch === '\\') {
			if (i + 1 >= input.length) return { error: 'Unclosed escape at end of command.' };
			if (input[i + 1] === '\n') {
				i += 1;
				continue;
			}
			if (input[i + 1] === '\r' && input[i + 2] === '\n') {
				i += 2;
				continue;
			}
			i += 1;
			current += input[i];
			started = true;
			continue;
		}
		current += ch;
		started = true;
	}
	if (quote) return { error: 'Unclosed quote in command.' };
	if (started) tokens.push(current);
	return { tokens };
}

function quoteShellArg(token) {
	if (token === '') return "''";
	if (/^[A-Za-z0-9_./:@~=-]+$/.test(token)) return token;
	return `'${token.replaceAll("'", "'\\''")}'`;
}

function formatShellCommand(command, args) {
	if (!command) return '';
	return [command, ...(args ?? [])].map(quoteShellArg).join(' ');
}

function parseJsonConfig(trimmed, isFragment = false) {
	let parsed;
	try {
		parsed = JSON.parse(trimmed);
	} catch {
		return {
			kind: 'json',
			error: 'Invalid JSON configuration. Check brackets, quotes, and commas.'
		};
	}
	if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
		return { kind: 'json', error: 'JSON configuration must be an object.' };
	}
	let serverKey = null;
	let serverCount = 1;
	let config = parsed;
	const container = isFragment ? parsed : (parsed.mcpServers ?? parsed.servers);
	if (container !== undefined) {
		if (!container || typeof container !== 'object' || Array.isArray(container)) {
			return { kind: 'json', error: 'JSON server map must be an object.' };
		}
		const entries = Object.entries(container);
		if (!entries.length) {
			return { kind: 'json', error: 'JSON configuration contains no servers.' };
		}
		serverCount = entries.length;
		[serverKey, config] = entries[0];
	}
	if (!config || typeof config !== 'object' || Array.isArray(config)) {
		return { kind: 'json', error: 'Server entry must be a JSON object.' };
	}
	if (typeof config.command !== 'string' || !config.command.trim()) {
		return { kind: 'json', error: 'JSON configuration must include a non-empty "command".' };
	}
	const args = config.args ?? [];
	if (!Array.isArray(args) || args.some((item) => typeof item !== 'string')) {
		return { kind: 'json', error: 'JSON "args" must be an array of strings.' };
	}
	let env = null;
	if (config.env !== undefined) {
		if (!config.env || typeof config.env !== 'object' || Array.isArray(config.env)) {
			return { kind: 'json', error: 'JSON "env" must be an object of string values.' };
		}
		for (const value of Object.values(config.env)) {
			if (typeof value !== 'string') {
				return { kind: 'json', error: 'JSON "env" values must be strings.' };
			}
		}
		env = config.env;
	}
	return {
		kind: 'json',
		command: config.command.trim(),
		args,
		env,
		serverKey,
		serverCount,
		raw: trimmed,
		error: null
	};
}

function parseLaunchInput(raw) {
	const trimmed = raw.trim();
	if (!trimmed) {
		return { kind: 'empty', command: '', args: [], env: null, serverKey: null, error: null };
	}
	if (trimmed.startsWith('{')) return parseJsonConfig(trimmed, false);
	if (/^"[^"]+"\s*:\s*\{/.test(trimmed)) {
		const body = trimmed.replace(/,\s*$/, '');
		return parseJsonConfig(`{${body}}`, true);
	}
	const tokenized = tokenizeShell(trimmed);
	if (tokenized.error) return { kind: 'command', error: tokenized.error };
	if (!tokenized.tokens.length) {
		return { kind: 'empty', command: '', args: [], env: null, serverKey: null, error: null };
	}
	return {
		kind: 'command',
		command: tokenized.tokens[0],
		args: tokenized.tokens.slice(1),
		env: null,
		serverKey: null,
		serverCount: 1,
		error: null
	};
}

function sameEnv(a, b) {
	const keysA = Object.keys(a);
	if (keysA.length !== Object.keys(b).length) return false;
	return keysA.every((key) => Object.hasOwn(b, key) && a[key] === b[key]);
}

function mount(backend, root, signal) {
	root.classList.add('mcp-settings');
	root.innerHTML = `
		<fieldset class="mcp-settings-controls" disabled>
			<div class="mcp-switcher" role="group" aria-label="MCP servers" data-switcher></div>
			<form>
				<label class="mcp-field">
					<span class="mcp-label">Name</span>
					<input name="name" required placeholder="Zotero">
				</label>
				<div class="mcp-field">
					<label for="mcp-launch-input" class="mcp-label">Command or pasted README config</label>
					<textarea id="mcp-launch-input" name="launch" rows="3" spellcheck="false" placeholder='npx -y @modelcontextprotocol/server-filesystem ~/docs&#10;or paste {"mcpServers": { ... }} from a README'></textarea>
					<div class="mcp-preview" data-preview hidden></div>
				</div>
				<details class="mcp-env-details" data-env-details>
					<summary>Environment variables (<span data-env-count>0</span>)</summary>
					<div class="mcp-env-body">
						<div class="mcp-env-rows" data-env-rows></div>
						<button type="button" class="mcp-ghost-btn" data-add-env>+ Add variable</button>
					</div>
				</details>
				<div class="mcp-connection-block">
					<div class="mcp-connection">
						<button type="button" data-test>Test connection</button>
						<span class="mcp-status-badge" data-connection-badge hidden></span>
						<span class="mcp-connection-hint" data-connection-hint></span>
					</div>
					<div class="mcp-error-alert" role="alert" data-connection-error hidden>
						<p class="mcp-error-summary" data-error-summary></p>
						<details class="mcp-stderr-details" data-stderr-details hidden>
							<summary>Show server output (stderr)</summary>
							<pre class="mcp-stderr-pre" data-stderr-pre></pre>
						</details>
					</div>
				</div>
				<section class="mcp-tool-section" data-tool-section hidden>
					<div class="mcp-tool-header">
						<h4>Agent tools</h4>
						<input type="search" class="mcp-filter" data-filter aria-label="Filter tools" placeholder="Filter tools…">
					</div>
					<div class="mcp-zero-warning" role="status" data-zero-warning hidden>
						No tools are selected for any agent — this server won't be called until you tick at least one.
					</div>
					<div class="mcp-matrix-wrap" data-matrix-wrap>
						<table class="mcp-matrix">
							<thead>
								<tr>
									<th scope="col" class="mcp-col-tool">Tool</th>
									${agents
										.map(
											([key, label]) => `
										<th scope="col" class="mcp-col-agent">
											<label class="mcp-col-header">
												<input type="checkbox" data-agent-all="${key}" aria-label="Select all tools for ${label}">
												<span>${label}</span>
												<span class="mcp-col-count" data-agent-count="${key}">0/0</span>
											</label>
										</th>
									`
										)
										.join('')}
								</tr>
							</thead>
							<tbody data-matrix-body></tbody>
						</table>
						<p class="mcp-matrix-empty" data-matrix-empty hidden></p>
					</div>
				</section>
				<div class="mcp-settings-actions">
					<span class="mcp-agent-summary" data-agent-summary hidden></span>
					<div class="mcp-action-buttons">
						<button type="button" class="mcp-danger-btn" data-remove hidden>Remove server</button>
						<div class="mcp-confirm" data-confirm hidden>
							<span>Remove this server?</span>
							<button type="button" class="mcp-danger-btn" data-delete>Remove</button>
							<button type="button" data-cancel>Cancel</button>
						</div>
						<button type="submit" class="mcp-primary">Save server</button>
					</div>
				</div>
			</form>
		</fieldset>
		<p data-status role="status"></p>
	`;

	const controls = root.querySelector('fieldset');
	const switcher = root.querySelector('[data-switcher]');
	const form = root.querySelector('form');
	const nameInput = form.elements.namedItem('name');
	const launchInput = form.elements.namedItem('launch');
	const preview = root.querySelector('[data-preview]');
	const envDetails = root.querySelector('[data-env-details]');
	const envCount = root.querySelector('[data-env-count]');
	const envRowsEl = root.querySelector('[data-env-rows]');
	const addEnvBtn = root.querySelector('[data-add-env]');
	const testBtn = root.querySelector('[data-test]');
	const connectionBadge = root.querySelector('[data-connection-badge]');
	const connectionHint = root.querySelector('[data-connection-hint]');
	const connectionError = root.querySelector('[data-connection-error]');
	const errorSummary = root.querySelector('[data-error-summary]');
	const stderrDetails = root.querySelector('[data-stderr-details]');
	const stderrPre = root.querySelector('[data-stderr-pre]');
	const toolSection = root.querySelector('[data-tool-section]');
	const filterInput = root.querySelector('[data-filter]');
	const zeroWarning = root.querySelector('[data-zero-warning]');
	const matrixBody = root.querySelector('[data-matrix-body]');
	const matrixEmpty = root.querySelector('[data-matrix-empty]');
	const agentSummary = root.querySelector('[data-agent-summary]');
	const saveBtn = root.querySelector('[type=submit]');
	const removeBtn = root.querySelector('[data-remove]');
	const confirmBox = root.querySelector('[data-confirm]');
	const status = root.querySelector('[data-status]');

	const headerCheckboxes = Object.fromEntries(
		agents.map(([key]) => [key, root.querySelector(`[data-agent-all="${key}"]`)])
	);
	const headerCounts = Object.fromEntries(
		agents.map(([key]) => [key, root.querySelector(`[data-agent-count="${key}"]`)])
	);

	let servers = {};
	let id = '';
	let catalog = [];
	let selections = {};
	let envRows = [];
	let tested = false;
	let nameAutoFilled = false;
	let lastAppliedJson = '';
	let lastAutoEnv = {};
	const expandedDescriptions = new Set();

	function showStatus(message, error = false) {
		status.textContent = message;
		status.classList.toggle('mcp-error', error);
	}

	function setConnectionState(state, text = '', error = null, details = '') {
		connectionBadge.hidden = !state;
		connectionBadge.className = 'mcp-status-badge';
		if (state) {
			connectionBadge.classList.add(`mcp-badge-${state}`);
			connectionBadge.textContent = text;
		}
		connectionHint.textContent = state ? '' : text;
		if (error) {
			connectionError.hidden = false;
			errorSummary.textContent = error;
			if (details) {
				stderrDetails.hidden = false;
				stderrDetails.open = false;
				stderrPre.textContent = details;
			} else {
				stderrDetails.hidden = true;
				stderrPre.textContent = '';
			}
		} else {
			connectionError.hidden = true;
			errorSummary.textContent = '';
			stderrDetails.hidden = true;
			stderrPre.textContent = '';
		}
	}

	function renderSwitcher() {
		switcher.replaceChildren();
		for (const saved of Object.values(servers)) {
			const chip = document.createElement('button');
			chip.type = 'button';
			chip.className = 'mcp-server-chip';
			chip.textContent = saved.name;
			chip.setAttribute('aria-pressed', String(id === saved.id));
			chip.addEventListener('click', () => changeServer(saved.id));
			switcher.append(chip);
		}
		const addBtn = document.createElement('button');
		addBtn.type = 'button';
		addBtn.className = 'mcp-server-chip mcp-add-chip';
		addBtn.dataset.add = '';
		addBtn.textContent = '+ Add server';
		addBtn.setAttribute('aria-pressed', String(id === ''));
		addBtn.addEventListener('click', () => {
			changeServer('');
			nameInput.focus();
		});
		switcher.append(addBtn);
	}

	function updateEnvCount() {
		const count = envRows.filter((row) => row.key.trim() || row.value.trim()).length;
		envCount.textContent = String(count);
	}

	function markLaunchDirty() {
		tested = false;
		catalog = [];
		selections = {};
		expandedDescriptions.clear();
		showStatus('');
		setConnectionState('', 'Test the connection to choose tools for this command.');
		renderMatrix();
	}

	function renderEnvRows() {
		envRowsEl.replaceChildren();
		envRows.forEach((row, index) => {
			const line = document.createElement('div');
			line.className = 'mcp-env-row';

			const keyInput = document.createElement('input');
			keyInput.type = 'text';
			keyInput.className = 'mcp-env-key';
			keyInput.placeholder = 'KEY';
			keyInput.spellcheck = false;
			keyInput.setAttribute('aria-label', 'Environment variable name');
			keyInput.value = row.key;
			keyInput.addEventListener('input', () => {
				row.key = keyInput.value;
				row.edited = true;
				updateEnvCount();
				markLaunchDirty();
			});

			const valInput = document.createElement('input');
			valInput.type = 'text';
			valInput.className = 'mcp-env-value';
			valInput.placeholder = 'value';
			valInput.spellcheck = false;
			valInput.setAttribute('aria-label', 'Environment variable value');
			valInput.value = row.value;
			valInput.addEventListener('input', () => {
				row.value = valInput.value;
				row.edited = true;
				updateEnvCount();
				markLaunchDirty();
			});

			const delBtn = document.createElement('button');
			delBtn.type = 'button';
			delBtn.className = 'mcp-env-remove';
			delBtn.setAttribute('aria-label', 'Remove variable');
			delBtn.textContent = '×';
			delBtn.addEventListener('click', () => {
				envRows.splice(index, 1);
				renderEnvRows();
				markLaunchDirty();
			});

			line.append(keyInput, valInput, delBtn);
			envRowsEl.append(line);
		});
		updateEnvCount();
	}

	function renderPreview(parsed) {
		preview.replaceChildren();
		if (parsed.kind === 'empty') {
			preview.hidden = true;
			return;
		}
		preview.hidden = false;
		if (parsed.error) {
			const badge = document.createElement('span');
			badge.className = 'mcp-preview-badge mcp-preview-error';
			badge.textContent = parsed.kind === 'json' ? 'JSON error' : 'Command error';
			const msg = document.createElement('span');
			msg.className = 'mcp-error';
			msg.textContent = parsed.error;
			preview.append(badge, msg);
			return;
		}
		const badge = document.createElement('span');
		badge.className = 'mcp-preview-badge';
		badge.textContent = parsed.kind === 'json' ? 'JSON detected' : 'Command';
		const summary = document.createElement('span');
		summary.className = 'mcp-preview-text';
		const argLabel = parsed.args.length === 1 ? '1 arg' : `${parsed.args.length} args`;
		summary.textContent =
			parsed.serverCount > 1 && parsed.serverKey
				? `${parsed.serverKey} (1 of ${parsed.serverCount}) · ${parsed.command} · ${argLabel}`
				: `${parsed.command} · ${argLabel}`;
		preview.append(badge, summary);
	}

	function applyJsonAutodetect(parsed) {
		if (parsed.kind !== 'json' || parsed.error || parsed.raw === lastAppliedJson) return;
		lastAppliedJson = parsed.raw;
		if (parsed.serverKey && (!nameInput.value.trim() || (!id && nameAutoFilled))) {
			nameInput.value = parsed.serverKey;
			nameAutoFilled = true;
		}
		const nextEnv = parsed.env ?? {};
		if (sameEnv(nextEnv, lastAutoEnv)) return;
		let addedAny = false;
		for (const [key, value] of Object.entries(nextEnv)) {
			if (Object.hasOwn(lastAutoEnv, key) && lastAutoEnv[key] === value) continue;
			const existing = envRows.find((row) => row.key === key);
			if (existing) {
				if (!existing.edited) existing.value = value;
			} else {
				envRows.push({ key, value, edited: false });
				addedAny = true;
			}
		}
		for (const key of Object.keys(lastAutoEnv)) {
			if (!Object.hasOwn(nextEnv, key)) {
				envRows = envRows.filter((row) => !(row.key === key && !row.edited));
			}
		}
		lastAutoEnv = { ...nextEnv };
		renderEnvRows();
		if (addedAny && envRows.length > 0) envDetails.open = true;
	}

	function syncMatrixSummary() {
		const total = catalog.length;
		let totalSelected = 0;
		const parts = [];
		for (const [key, label] of agents) {
			const count = (selections[key] ?? []).length;
			totalSelected += count;
			parts.push(`${label} ${count}`);
			headerCounts[key].textContent = `${count}/${total}`;
			const cb = headerCheckboxes[key];
			cb.disabled = total === 0;
			cb.checked = total > 0 && count === total;
			cb.indeterminate = count > 0 && count < total;
		}
		zeroWarning.hidden = !tested || total === 0 || totalSelected > 0;
		agentSummary.hidden = !tested;
		agentSummary.textContent = parts.join(' · ');
	}

	function renderMatrix() {
		toolSection.hidden = !tested;
		saveBtn.disabled = !tested;
		const query = filterInput.value.toLowerCase().trim();
		const visible = catalog.filter((tool) =>
			`${tool.name} ${tool.description}`.toLowerCase().includes(query)
		);
		matrixBody.replaceChildren();
		matrixEmpty.hidden = visible.length > 0;
		if (!visible.length) {
			matrixEmpty.textContent = catalog.length
				? 'No matching tools.'
				: 'This server offers no tools.';
		}
		for (const tool of visible) {
			const tr = document.createElement('tr');
			const toolCell = document.createElement('td');
			toolCell.className = 'mcp-tool-cell';

			const title = document.createElement('div');
			title.className = 'mcp-tool-name';
			title.textContent = tool.name;
			toolCell.append(title);

			if (tool.description) {
				const expanded = expandedDescriptions.has(tool.name);
				const desc = document.createElement('p');
				desc.className = expanded ? 'mcp-tool-desc mcp-tool-desc-expanded' : 'mcp-tool-desc';
				desc.textContent = tool.description;
				desc.title = tool.description;
				toolCell.append(desc);

				const maybeLong =
					tool.description.length > LONG_DESCRIPTION_CHARS || tool.description.includes('\n');
				const toggleBtn = document.createElement('button');
				toggleBtn.type = 'button';
				toggleBtn.className = 'mcp-desc-toggle';
				toggleBtn.hidden = !maybeLong && !expanded;
				toggleBtn.textContent = expanded ? 'Less' : 'More';
				toggleBtn.setAttribute('aria-expanded', String(expanded));

				const toggleDesc = () => {
					const nowExpanded = !expandedDescriptions.has(tool.name);
					if (nowExpanded) expandedDescriptions.add(tool.name);
					else expandedDescriptions.delete(tool.name);
					desc.classList.toggle('mcp-tool-desc-expanded', nowExpanded);
					toggleBtn.textContent = nowExpanded ? 'Less' : 'More';
					toggleBtn.setAttribute('aria-expanded', String(nowExpanded));
				};
				toggleBtn.addEventListener('click', toggleDesc);
				desc.addEventListener('click', () => {
					if (!toggleBtn.hidden) toggleDesc();
				});
				toolCell.append(toggleBtn);

				if (!maybeLong && !expanded) {
					requestAnimationFrame(() => {
						if (!signal.aborted && desc.isConnected && desc.scrollHeight > desc.clientHeight + 1) {
							toggleBtn.hidden = false;
						}
					});
				}
			}

			tr.append(toolCell);

			for (const [agentKey, label] of agents) {
				const td = document.createElement('td');
				td.className = 'mcp-agent-cell';
				const cb = document.createElement('input');
				cb.type = 'checkbox';
				cb.dataset.agent = agentKey;
				cb.dataset.tool = tool.name;
				cb.checked = (selections[agentKey] ?? []).includes(tool.name);
				cb.setAttribute('aria-label', `${tool.name} for ${label}`);
				cb.addEventListener('change', () => {
					const current = selections[agentKey] ?? [];
					selections[agentKey] = cb.checked
						? current.includes(tool.name)
							? current
							: [...current, tool.name]
						: current.filter((item) => item !== tool.name);
					syncMatrixSummary();
				});
				td.append(cb);
				tr.append(td);
			}
			matrixBody.append(tr);
		}
		syncMatrixSummary();
	}

	function collectEnv() {
		const env = {};
		for (const row of envRows) {
			const key = row.key.trim();
			if (!key && !row.value.trim()) continue;
			if (!key) throw new Error('Enter a variable name for every non-empty environment value.');
			if (key.includes('=') || key.includes('\0')) {
				throw new Error(`Invalid environment variable name: ${key}`);
			}
			if (Object.hasOwn(env, key)) {
				throw new Error(`Duplicate environment variable: ${key}`);
			}
			env[key] = row.value;
		}
		return env;
	}

	function launchConfig() {
		const parsed = parseLaunchInput(launchInput.value);
		if (parsed.error) throw new Error(parsed.error);
		if (parsed.kind === 'empty' || !parsed.command) {
			throw new Error('Enter a command or paste an MCP server JSON config.');
		}
		return {
			command: parsed.command,
			args: parsed.args,
			env: collectEnv()
		};
	}

	function edit(serverId) {
		id = serverId;
		const server = servers[id] ?? blankServer();
		nameAutoFilled = false;
		lastAppliedJson = '';
		lastAutoEnv = {};
		expandedDescriptions.clear();
		nameInput.value = server.name;
		launchInput.value = formatShellCommand(server.command, server.args);
		envRows = Object.entries(server.env ?? {}).map(([key, value]) => ({
			key,
			value,
			edited: true
		}));
		envDetails.open = false;
		catalog = server.tools ?? [];
		selections = structuredClone(server.selections ?? {});
		tested = Boolean(id);
		filterInput.value = '';
		removeBtn.hidden = !id;
		confirmBox.hidden = true;
		renderSwitcher();
		renderEnvRows();
		renderPreview(parseLaunchInput(launchInput.value));
		if (tested) {
			const toolWord = catalog.length === 1 ? 'tool' : 'tools';
			setConnectionState('ok', `Connected · ${catalog.length} ${toolWord}`);
		} else {
			setConnectionState('');
		}
		renderMatrix();
	}

	function changeServer(serverId) {
		edit(serverId);
		showStatus('');
	}

	async function run(action, onError) {
		controls.disabled = true;
		try {
			await action();
		} catch (error) {
			if (!signal.aborted) {
				const message = error instanceof Error ? error.message : String(error);
				if (onError) onError(message, error?.details ?? '');
				else showStatus(message, true);
			}
		} finally {
			if (!signal.aborted) controls.disabled = false;
		}
	}

	function accepted(response) {
		if (response.error) {
			const err = new Error(response.error);
			err.details = response.details ?? '';
			throw err;
		}
		return response;
	}

	nameInput.addEventListener('input', () => {
		nameAutoFilled = false;
	});

	launchInput.addEventListener('input', () => {
		const parsed = parseLaunchInput(launchInput.value);
		renderPreview(parsed);
		applyJsonAutodetect(parsed);
		markLaunchDirty();
	});

	addEnvBtn.addEventListener('click', () => {
		envRows.push({ key: '', value: '', edited: true });
		envDetails.open = true;
		renderEnvRows();
		const inputs = envRowsEl.querySelectorAll('.mcp-env-key');
		inputs[inputs.length - 1]?.focus();
	});

	filterInput.addEventListener('input', renderMatrix);

	for (const [agentKey] of agents) {
		headerCheckboxes[agentKey].addEventListener('change', (event) => {
			const checked = event.currentTarget.checked;
			selections[agentKey] = checked ? catalog.map((tool) => tool.name) : [];
			for (const cb of matrixBody.querySelectorAll(`input[data-agent="${agentKey}"]`)) {
				cb.checked = checked;
			}
			syncMatrixSummary();
		});
	}

	testBtn.addEventListener('click', () =>
		run(
			async () => {
				showStatus('');
				setConnectionState('busy', 'Connecting…');
				const response = accepted(await backend.test_connection(launchConfig()));
				if (signal.aborted) return;
				catalog = response.tools;
				const names = new Set(catalog.map((tool) => tool.name));
				for (const [agentKey, selected] of Object.entries(selections)) {
					selections[agentKey] = selected.filter((tool) => names.has(tool));
				}
				expandedDescriptions.clear();
				tested = true;
				renderMatrix();
				const toolWord = catalog.length === 1 ? 'tool' : 'tools';
				setConnectionState('ok', `Connected · ${catalog.length} ${toolWord}`);
			},
			(message, details) => {
				setConnectionState('err', 'Connection failed', message, details);
			}
		)
	);

	form.addEventListener('submit', (event) => {
		event.preventDefault();
		if (!tested) return;
		void run(async () => {
			const response = accepted(
				await backend.save_server({
					id: id || null,
					server: {
						name: nameInput.value.trim(),
						...launchConfig(),
						tools: catalog,
						selections
					}
				})
			);
			if (signal.aborted) return;
			const server = response.server;
			servers[server.id] = server;
			edit(server.id);
			showStatus('Saved. Changes apply on the next turn.');
		});
	});

	removeBtn.addEventListener('click', () => {
		confirmBox.hidden = false;
		removeBtn.hidden = true;
		root.querySelector('[data-cancel]').focus();
	});

	root.querySelector('[data-cancel]').addEventListener('click', () => {
		confirmBox.hidden = true;
		removeBtn.hidden = false;
		removeBtn.focus();
	});

	root.querySelector('[data-delete]').addEventListener('click', () =>
		run(async () => {
			accepted(await backend.remove_server(id));
			if (signal.aborted) return;
			delete servers[id];
			changeServer(Object.keys(servers)[0] ?? '');
			showStatus('Server removed. Changes apply on the next turn.');
		})
	);

	edit('');
	void run(async () => {
		const saved = await backend.get_servers();
		if (signal.aborted) return;
		servers = saved;
		edit(Object.keys(servers)[0] ?? '');
	});
}

export function activate(ctx) {
	ctx.registerSettings({
		mount(container, signal) {
			mount(ctx.backend, container, signal);
		}
	});
}
