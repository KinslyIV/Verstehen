import { cpSync, mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';

const math = resolve(
	import.meta.dirname,
	'../backend/src/verstehen/core_plugins/marimo-visualizer/dist/backend/math'
);

function copy(source, destination, files) {
	const output = join(math, destination);
	mkdirSync(output, { recursive: true });
	for (const [from, to] of Object.entries(files)) {
		cpSync(join(import.meta.dirname, 'node_modules', source, from), join(output, to), {
			recursive: true
		});
	}
}

copy('marimo-katex', 'katex', {
	LICENSE: 'LICENSE',
	'dist/katex.mjs': 'katex.mjs',
	'dist/katex.min.css': 'katex.min.css',
	'dist/fonts': 'fonts'
});
copy('mathjax', 'mathjax', {
	LICENSE: 'LICENSE',
	'es5/tex-mml-svg.js': 'tex-mml-svg.js',
	'es5/input/tex/extensions': 'input/tex/extensions'
});
