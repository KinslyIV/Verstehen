/** Runs a generated pi extension the way pi would: registers it, then fires one `agent_settled`. */
import { pathToFileURL } from 'node:url';

const [extension, sessionId, sessionFile] = process.argv.slice(2);
const realFetch = globalThis.fetch;
let posted = Promise.resolve(null);
globalThis.fetch = (url, init) => (posted = realFetch(url, init));
let mcp = null;
const handlers = {};
const { default: register } = await import(pathToFileURL(extension).href);
register({
	registerMcpServer: (name, config) => (mcp = { name, ...config }),
	on: (event, handler) => (handlers[event] = handler)
});
handlers.agent_settled?.(
	{ aborted: false },
	{ sessionManager: { getSessionId: () => sessionId, getSessionFile: () => sessionFile } }
);
const response = await posted.catch(() => null);
const authorization = mcp?.headers?.Authorization;
if (mcp) mcp.headers = { Authorization: authorization === `Bearer ${process.env.VERSTEHEN_CODE_TOKEN}` ? 'pane token' : 'other' };
console.log(JSON.stringify({ mcp, status: response?.status ?? null }));
