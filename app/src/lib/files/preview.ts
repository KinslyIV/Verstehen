import type { PreviewKind } from '#lib/api/client.js';

const IMAGE_SUFFIXES = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg']);
const MARKDOWN_SUFFIXES = new Set(['.md', '.markdown']);
const CODE_LANGUAGES: Record<string, string> = {
	'.txt': 'text',
	'.tex': 'latex',
	'.bib': 'bibtex',
	'.py': 'python',
	'.ts': 'typescript',
	'.tsx': 'tsx',
	'.js': 'javascript',
	'.jsx': 'jsx',
	'.mjs': 'javascript',
	'.cjs': 'javascript',
	'.svelte': 'svelte',
	'.html': 'html',
	'.css': 'css',
	'.scss': 'scss',
	'.json': 'json',
	'.jsonl': 'json',
	'.yaml': 'yaml',
	'.yml': 'yaml',
	'.toml': 'toml',
	'.ini': 'ini',
	'.cfg': 'ini',
	'.conf': 'ini',
	'.sh': 'bash',
	'.bash': 'bash',
	'.zsh': 'bash',
	'.c': 'c',
	'.h': 'c',
	'.cpp': 'cpp',
	'.hpp': 'cpp',
	'.rs': 'rust',
	'.go': 'go',
	'.java': 'java',
	'.kt': 'kotlin',
	'.rb': 'ruby',
	'.sql': 'sql',
	'.xml': 'xml',
	'.csv': 'csv',
	'.tsv': 'tsv',
	'.r': 'r',
	'.jl': 'julia',
	'.m': 'matlab',
	'.lua': 'lua',
	'.nix': 'nix',
	'.diff': 'diff',
	'.patch': 'diff',
	'.log': 'log',
	'.rst': 'rst'
};
const NAMED_LANGUAGES: Record<string, string> = {
	makefile: 'make',
	dockerfile: 'docker',
	'.gitignore': 'text',
	readme: 'text',
	license: 'text'
};

export const fileName = (path: string) => path.replace(/\/+$/, '').split('/').pop() || path;

const suffixOf = (path: string) => {
	const name = fileName(path);
	const dot = name.lastIndexOf('.');
	return dot > 0 ? name.slice(dot).toLowerCase() : '';
};

/** What the viewer renders a file as, decided by its name alone (mirrors the backend). */
export function previewKindFromPath(path: string): PreviewKind {
	const suffix = suffixOf(path);
	if (suffix === '.pdf') return 'pdf';
	if (MARKDOWN_SUFFIXES.has(suffix)) return 'markdown';
	if (IMAGE_SUFFIXES.has(suffix)) return 'image';
	if (suffix in CODE_LANGUAGES || fileName(path).toLowerCase() in NAMED_LANGUAGES) return 'code';
	return 'unsupported';
}

/** The Shiki language id for a code file; `text` when unknown. */
export function languageForPath(path: string): string {
	return CODE_LANGUAGES[suffixOf(path)] ?? NAMED_LANGUAGES[fileName(path).toLowerCase()] ?? 'text';
}

/** The absolute path of a relative image beside a Markdown file, or null when it is not safe. */
export function resolveRelativeImagePath(markdownPath: string, src: string): string | null {
	if (/^[a-z][a-z0-9+.-]*:/i.test(src) || src.startsWith('/') || src.startsWith('\\')) return null;
	const target = src.split(/[?#]/)[0];
	let relative: string;
	try {
		relative = decodeURIComponent(target);
	} catch {
		return null;
	}
	if (relative.includes('\0') || relative.includes('\\') || /(^|\/)\.{0,2}$/.test(relative)) {
		return null;
	}
	const resolved = markdownPath.split('/').slice(0, -1);
	for (const part of relative.split('/')) {
		if (part === '' || part === '.') continue;
		if (part !== '..') resolved.push(part);
		else if (resolved.length > 1) resolved.pop();
		else return null;
	}
	return resolved.join('/');
}

/** Whether a file path is an attached file or lies inside an attached folder. */
export function isInsideRoots(
	path: string,
	roots: { path: string; kind: 'folder' | 'file' }[]
): boolean {
	return roots.some(
		(root) =>
			path === root.path ||
			(root.kind === 'folder' && path.startsWith(root.path.replace(/\/+$/, '') + '/'))
	);
}
