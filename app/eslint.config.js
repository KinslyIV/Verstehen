import boundaries from 'eslint-plugin-boundaries';
import prettier from 'eslint-config-prettier';
import path from 'node:path';
import js from '@eslint/js';
import svelte from 'eslint-plugin-svelte';
import { defineConfig, globalIgnores, includeIgnoreFile } from 'eslint/config';
import globals from 'globals';
import ts from 'typescript-eslint';

const gitignorePath = path.resolve(import.meta.dirname, '.gitignore');

const bareAbort = {
	selector: "CallExpression[callee.property.name='abort'][arguments.length=0]",
	message:
		"Pass ABORTED from '#lib/abort.js': abort() without a reason records the caller's stack, which pins its DOM."
};

const nativeSelect = {
	selector: [
		"SvelteElement[name.name='select']",
		"CallExpression[callee.object.name='document'][callee.property.name='createElement'][arguments.0.value='select']",
		"CallExpression[callee.object.name='document'][callee.property.value='createElement'][arguments.0.value='select']"
	].join(', '),
	message: 'Use #lib/components/ui/select/ in Svelte or ctx.ui.mountSelect in plugins.'
};

export default defineConfig(
	includeIgnoreFile(gitignorePath),
	globalIgnores(['android/']),
	js.configs.recommended,
	ts.configs.recommended,
	svelte.configs.recommended,
	prettier,
	svelte.configs.prettier,
	{
		languageOptions: { globals: { ...globals.browser, ...globals.node } },
		rules: {
			// typescript-eslint strongly recommend that you do not use the no-undef lint rule on TypeScript projects.
			// see: https://typescript-eslint.io/troubleshooting/faqs/eslint/#i-get-errors-from-the-no-undef-rule-about-global-variables-not-being-defined-even-though-there-are-no-typescript-errors
			'no-undef': 'off'
		}
	},
	{
		files: ['**/*.svelte', '**/*.svelte.ts', '**/*.svelte.js'],
		languageOptions: {
			parserOptions: {
				projectService: true,
				extraFileExtensions: ['.svelte'],
				parser: ts.parser
			}
		}
	},
	{
		// These sinks receive sanitized KaTeX HAST or Pele SVG with links and images disabled.
		files: ['src/lib/markdown/nodes.svelte', 'src/lib/markdown/mermaid-block.svelte'],
		rules: { 'svelte/no-at-html-tags': 'off' }
	},
	{
		files: ['src/lib/markdown/safe-link.svelte'],
		rules: { 'svelte/no-navigation-without-resolve': 'off' }
	},
	{
		files: ['src/lib/components/ui/button/button.svelte'],
		rules: { 'svelte/no-navigation-without-resolve': 'off' }
	},
	{
		files: ['src/**/*.{ts,js,svelte}'],
		plugins: { boundaries },
		settings: {
			'boundaries/root-path': import.meta.dirname,
			'boundaries/files': [{ pattern: 'src/lib/utils.ts', category: 'utils' }],
			'import/resolver': { typescript: { project: './tsconfig.json' } },
			'boundaries/elements': [
				{ type: 'api', pattern: 'src/lib/api' },
				{ type: 'ui', pattern: 'src/lib/components/ui' },
				{ type: 'lib', pattern: 'src/lib' },
				{ type: 'routes', pattern: 'src/routes' }
			]
		},
		rules: {
			'boundaries/dependencies': [
				'error',
				{
					default: 'allow',
					checkUnknownLocals: true,
					policies: [
						{
							from: { element: { type: ['ui', 'lib', 'routes'] } },
							disallow: { to: { element: { type: 'api' }, file: { path: '**/*.d.ts' } } },
							message:
								'Move generated API type imports into src/lib/api/; expose app types from the API client.'
						},
						{
							from: { element: { type: 'ui' } },
							disallow: { to: { module: { origin: 'local' } } },
							message:
								'Move app-specific code out of src/lib/components/ui/; import only UI files, #lib/utils, or npm packages.'
						},
						{
							from: { element: { type: 'ui' } },
							allow: { to: [{ element: { type: 'ui' } }, { file: { categories: 'utils' } }] }
						},
						{
							from: { element: { type: ['api', 'ui', 'lib'] } },
							disallow: { to: { element: { type: 'routes' } } },
							message: 'Move shared code into src/lib/; src/lib/ must never import src/routes/.'
						}
					]
				}
			]
		}
	},
	{
		files: ['src/lib/api/**/*.{ts,js,svelte}'],
		rules: { 'no-restricted-syntax': ['error', bareAbort, nativeSelect] }
	},
	{
		files: ['src/**/*.{ts,js,svelte}'],
		ignores: ['src/lib/api/**'],
		rules: {
			'no-restricted-globals': [
				'error',
				{
					name: 'fetch',
					message: 'Move HTTP requests into src/lib/api/.'
				}
			],
			'no-restricted-syntax': [
				'error',
				bareAbort,
				nativeSelect,
				{
					selector:
						"MemberExpression[property.name='fetch'], MemberExpression[computed=true][property.value='fetch']",
					message: 'Move HTTP requests into src/lib/api/.'
				}
			]
		}
	},
	{
		// Needs the app stylesheet so Tailwind layout applies in the browser test.
		files: [
			'src/lib/files/pdf-viewer.svelte.test.ts',
			'src/lib/jobs/lesson-demo-docking.svelte.test.ts',
			'src/lib/jobs/lesson-demos.svelte.test.ts',
			'src/lib/plugins/plugin-panel.svelte.test.ts',
			'src/lib/questions/answered-card.svelte.test.ts',
			'src/lib/questions/dock-height.svelte.test.ts',
			'src/lib/questions/question-layout.svelte.test.ts',
			'src/lib/components/session-list.svelte.test.ts',
			'src/lib/components/session-thread.svelte.test.ts',
			'src/lib/session/deferred-row.svelte.test.ts'
		],
		rules: { 'boundaries/dependencies': 'off' }
	}
);
