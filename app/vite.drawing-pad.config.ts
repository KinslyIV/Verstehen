import { cpSync, existsSync, mkdirSync } from 'node:fs';
import path from 'node:path';
import { defineConfig } from 'vite';

const outDir = path.resolve(
	import.meta.dirname,
	'../backend/src/verstehen/core_plugins/drawing-pad/dist/pad'
);
const excalidrawFonts = path.resolve(
	import.meta.dirname,
	'node_modules/@excalidraw/excalidraw/dist/prod/fonts'
);

export default defineConfig({
	root: path.resolve(import.meta.dirname, 'drawing-pad'),
	base: '/',
	define: {
		'process.env.IS_PREACT': JSON.stringify('false')
	},
	build: {
		outDir,
		emptyOutDir: true
	},
	plugins: [
		{
			name: 'copy-excalidraw-fonts',
			closeBundle() {
				if (!existsSync(excalidrawFonts)) return;
				const destination = path.join(outDir, 'excalidraw-assets/fonts');
				mkdirSync(destination, { recursive: true });
				cpSync(excalidrawFonts, destination, { recursive: true });
			}
		}
	]
});
