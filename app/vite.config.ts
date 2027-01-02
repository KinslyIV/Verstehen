import { createReadStream, existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { playwright } from '@vitest/browser-playwright';
import tailwindcss from '@tailwindcss/vite';
import { searchForWorkspaceRoot, type Connect } from 'vite';
import { defineConfig, type Plugin } from 'vitest/config';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';

const client = process.env.PUBLIC_VERSTEHEN_CLIENT ?? 'sidecar';
const outputSuffix = client === 'sidecar' ? '' : `-${client}`;

/** font-ligatures lazily requires Node-only font lookup that `loadBuffer` never calls. */
const fontLigaturesWithoutNode: Plugin = {
	name: 'font-ligatures-without-node',
	enforce: 'pre',
	resolveId: {
		filter: { id: /^(font-finder|util)$/ },
		handler(_id, importer) {
			if (importer?.includes('/node_modules/font-ligatures/')) return '\0empty-module';
		}
	},
	load: (id) => (id === '\0empty-module' ? 'module.exports = {};' : undefined)
};

const pdfjsRoot = path.resolve(import.meta.dirname, 'node_modules/pdfjs-dist');
const pdfjsFolders = ['cmaps', 'standard_fonts', 'iccs'];
const pdfjsWasmFallbacks = ['openjpeg_nowasm_fallback.js', 'jbig2_nowasm_fallback.js'];
const pdfjsContentTypes: Record<string, string> = {
	'.js': 'text/javascript',
	'.ttf': 'font/ttf',
	'.icc': 'application/octet-stream'
};

/** Serves PDF.js CMaps, fonts, ICC profiles and JS decoders at /pdfjs/ and emits them into the build. */
function pdfjsAssets(): Plugin {
	const isServed = (relative: string) =>
		pdfjsFolders.includes(relative.split('/')[0]) ||
		(relative.startsWith('wasm/') && pdfjsWasmFallbacks.includes(relative.slice(5)));
	const serve: Connect.NextHandleFunction = (request, response, next) => {
		const url = new URL(request.url ?? '', 'http://localhost');
		const match = /^\/pdfjs\/(.+)$/.exec(decodeURIComponent(url.pathname));
		const file = match && path.resolve(pdfjsRoot, match[1]);
		if (
			!match ||
			!file?.startsWith(pdfjsRoot + path.sep) ||
			!isServed(match[1]) ||
			!existsSync(file) ||
			!statSync(file).isFile()
		)
			return next();
		response.setHeader(
			'Content-Type',
			pdfjsContentTypes[path.extname(file)] ?? 'application/octet-stream'
		);
		createReadStream(file).pipe(response);
	};
	return {
		name: 'pdfjs-assets',
		configureServer: (server) => void server.middlewares.use(serve),
		configurePreviewServer: (server) => void server.middlewares.use(serve),
		generateBundle() {
			if (this.environment.name !== 'client') return;
			const emit = (relative: string) =>
				this.emitFile({
					type: 'asset',
					fileName: `pdfjs/${relative}`,
					source: readFileSync(path.join(pdfjsRoot, relative))
				});
			for (const folder of pdfjsFolders)
				for (const file of readdirSync(path.join(pdfjsRoot, folder))) emit(`${folder}/${file}`);
			for (const name of pdfjsWasmFallbacks) emit(`wasm/${name}`);
		}
	};
}

export default defineConfig({
	define: {
		__VERSTEHEN_CLIENT__: JSON.stringify(client),
		__VERSTEHEN_EXTRA_HOSTS__: JSON.stringify(process.env.PUBLIC_VERSTEHEN_EXTRA_HOSTS ?? '')
	},
	plugins: [
		fontLigaturesWithoutNode,
		tailwindcss(),
		pdfjsAssets(),
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},

			outDir: `.svelte-kit${outputSuffix}`,
			adapter: adapter({ fallback: 'index.html', pages: `build${outputSuffix}` })
		})
	],
	server: {
		// Tests of a built-in plugin's frontend import its files from the backend package.
		fs: {
			allow: [
				searchForWorkspaceRoot(process.cwd()),
				path.resolve(import.meta.dirname, '../backend/src')
			]
		},
		proxy: {
			'/api': {
				target: `http://127.0.0.1:${process.env.VERSTEHEN_PORT ?? '8765'}`,
				changeOrigin: false,
				ws: true
			}
		}
	},
	preview: {
		proxy: {
			'/api': {
				target: `http://127.0.0.1:${process.env.VERSTEHEN_PORT ?? '8765'}`,
				changeOrigin: false,
				ws: true
			}
		}
	},
	test: {
		expect: { requireAssertions: true },
		attachmentsDir: '.svelte-kit/vitest-artifacts',
		projects: [
			{
				extends: './vite.config.ts',
				optimizeDeps: {
					include: [
						'@capacitor/app',
						'@lucide/svelte',
						'@lucide/svelte/icons/panel-left',
						'@lucide/svelte/icons/x',
						'@milkdown/crepe',
						'@milkdown/kit/component/code-block',
						'@milkdown/kit/plugin/listener',
						'@milkdown/kit/preset/commonmark',
						'@xterm/xterm',
						'@xterm/addon-fit',
						'@xterm/addon-web-links',
						'@xterm/addon-webgl',
						'@xterm/addon-image',
						'bits-ui',
						'paneforge',
						'tailwind-variants',
						'shiki',
						'shiki/core',
						'shiki/engine/javascript',
						'shiki/langs',
						'shiki/themes',
						'pele',
						'mode-watcher',
						'@streamdown/cjk',
						'unified',
						'remark-parse',
						'remark-gfm',
						'remark-math',
						'remark-breaks',
						'mdast-util-gfm-task-list-item',
						'mdast-util-to-markdown',
						'remark-rehype',
						'rehype-raw',
						'rehype-sanitize',
						'rehype-harden',
						'rehype-katex',
						'remend',
						'mdast-util-from-markdown',
						'mdast-util-math',
						'micromark-extension-math',
						'hast-util-to-html',
						'hast-util-to-text',
						'unist-util-visit',
						'cn'
					]
				},
				test: {
					name: 'client',
					include: ['src/**/*.svelte.{test,spec}.ts'],
					setupFiles: ['vitest-browser-svelte'],
					browser: {
						enabled: true,
						provider: playwright({ launchOptions: { channel: 'chromium' } }),
						instances: [{ browser: 'chromium' }],
						headless: true,
						screenshotDirectory: '.svelte-kit/vitest',
						commands: {
							async refusePdf({ page }, status: number) {
								await page.route('**/test-pdf-refused', (route) => route.fulfill({ status }), {
									times: 1
								});
							},
							async setColorScheme({ page }, colorScheme: 'dark' | 'light') {
								await page.emulateMedia({ colorScheme });
							}
						},
						viewport: { width: 1280, height: 800 }
					}
				}
			},
			{
				extends: './vite.config.ts',
				test: {
					name: 'server',
					environment: 'node',
					include: ['src/**/*.{test,spec}.{js,ts}'],
					exclude: ['src/**/*.svelte.{test,spec}.{js,ts}']
				}
			}
		]
	}
});
