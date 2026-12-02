import { playwright } from '@vitest/browser-playwright';
import tailwindcss from '@tailwindcss/vite';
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

export default defineConfig({
	define: {
		__VERSTEHEN_CLIENT__: JSON.stringify(client),
		__VERSTEHEN_EXTRA_HOSTS__: JSON.stringify(process.env.PUBLIC_VERSTEHEN_EXTRA_HOSTS ?? '')
	},
	plugins: [
		fontLigaturesWithoutNode,
		tailwindcss(),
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
						'@xterm/xterm',
						'@xterm/addon-fit',
						'@xterm/addon-web-links',
						'@xterm/addon-webgl',
						'bits-ui',
						'paneforge',
						'tailwind-variants',
						'shiki',
						'mermaid',
						'mode-watcher',
						'@streamdown/cjk',
						'unified',
						'remark-parse',
						'remark-gfm',
						'remark-math',
						'remark-breaks',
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
