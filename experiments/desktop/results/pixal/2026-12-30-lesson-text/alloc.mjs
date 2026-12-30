// Usage: node alloc.mjs ALLOC_JSON SPA_DIR (built with --sourcemap). Bytes allocated by package.
import { readFileSync, existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const require = createRequire(new URL('../../../../../app/package.json', import.meta.url));
const { TraceMap, originalPositionFor } = require('@jridgewell/trace-mapping');
const [file, spa] = process.argv.slice(2);
const maps = new Map();

function source({ url, lineNumber, columnNumber }) {
	if (!url) return '(native)';
	const path = join(spa, new URL(url).pathname) + '.map';
	if (!maps.has(path))
		maps.set(path, existsSync(path) ? new TraceMap(readFileSync(path, 'utf8')) : null);
	const map = maps.get(path);
	if (!map) return '(unmapped)';
	return originalPositionFor(map, { line: lineNumber + 1, column: columnNumber }).source ?? url;
}

function owner(path) {
	const inModules = path.split('node_modules/').at(-1);
	if (inModules !== path) {
		const [first, second] = inModules.split('/');
		return first.startsWith('@') ? `${first}/${second}` : first;
	}
	return path.replace(/^.*\/(src|\.svelte-kit)\//, '$1/');
}

const self = {};
const parsing = {};
let total = 0;
function walk(node, stack, inParse) {
	const frame = node.callFrame;
	const where = owner(source(frame));
	const next = where === '(native)' ? stack : where;
	const parse = inParse || frame.functionName === 'parseMarkdown';
	if (node.selfSize) {
		total += node.selfSize;
		self[next] = (self[next] ?? 0) + node.selfSize;
		if (parse) parsing[next] = (parsing[next] ?? 0) + node.selfSize;
	}
	for (const child of node.children) walk(child, next, parse);
}
walk(JSON.parse(readFileSync(file, 'utf8')).head, '(root)', false);

function table(title, counts) {
	const sum = Object.values(counts).reduce((a, b) => a + b, 0);
	console.log(`\n${title}: ${(sum / 1e6).toFixed(1)} MB`);
	const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]);
	for (const [name, bytes] of rows.slice(0, 18))
		console.log(`  ${(bytes / 1e6).toFixed(1).padStart(6)}  ${name}`);
}
table('allocated while opening, by nearest source', self);
table('of that, inside parseMarkdown', parsing);
console.log(`total ${(total / 1e6).toFixed(1)} MB`);
