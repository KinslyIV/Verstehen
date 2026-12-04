import { bundledLanguages } from 'shiki';
import { expect, test } from 'vitest';
import {
	fileName,
	isInsideRoots,
	languageForPath,
	previewKindFromPath,
	resolveRelativeImagePath
} from './preview.js';

test('files_are_classified_by_extension_or_well_known_name', () => {
	expect(previewKindFromPath('/a/Lecture.PDF')).toBe('pdf');
	expect(previewKindFromPath('/a/notes.md')).toBe('markdown');
	expect(previewKindFromPath('/a/fig.svg')).toBe('image');
	expect(previewKindFromPath('/a/main.py')).toBe('code');
	expect(previewKindFromPath('/a/Makefile')).toBe('code');
	expect(previewKindFromPath('/a/.gitignore')).toBe('code');
	expect(previewKindFromPath('/a/archive.zip')).toBe('unsupported');
	expect(previewKindFromPath('/a/noextension')).toBe('unsupported');
});

test('every_code_language_is_a_shiki_language_or_plain_text', () => {
	for (const path of [
		'a.py',
		'a.ts',
		'a.svelte',
		'a.tex',
		'Makefile',
		'Dockerfile',
		'a.log',
		'a.rst'
	])
		expect(
			languageForPath(`/x/${path}`) in bundledLanguages || languageForPath(path) === 'text'
		).toBe(true);
	expect(languageForPath('/x/a.py')).toBe('python');
	expect(languageForPath('/x/unknown.zzz')).toBe('text');
});

test('file_names_come_from_the_last_path_segment', () => {
	expect(fileName('/a/b/c.md')).toBe('c.md');
	expect(fileName('/a/b/')).toBe('b');
});

test('relative_images_resolve_beside_the_markdown_file', () => {
	expect(resolveRelativeImagePath('/docs/notes/a.md', './img.png')).toBe('/docs/notes/img.png');
	expect(resolveRelativeImagePath('/docs/notes/a.md', 'figures/a.svg')).toBe(
		'/docs/notes/figures/a.svg'
	);
	expect(resolveRelativeImagePath('/docs/notes/a.md', 'my%20pic.png?x=1#y')).toBe(
		'/docs/notes/my pic.png'
	);
});

test('external_absolute_and_traversing_image_sources_are_blocked', () => {
	for (const src of [
		'http://evil.test/a.png',
		'https://evil.test/a.png',
		'data:image/png;base64,AAAA',
		'javascript:alert(1)',
		'//evil.test/a.png',
		'/etc/passwd',
		'a\\b.png',
		'dir/',
		'..',
		'a%00.png',
		'%E0%A4%A.png',
		''
	])
		expect(resolveRelativeImagePath('/docs/notes/a.md', src), src).toBeNull();
	expect(resolveRelativeImagePath('/a.md', '../secret.png')).toBeNull();
});

test('parent_directory_segments_resolve_against_the_markdown_directory', () => {
	expect(resolveRelativeImagePath('/docs/notes/a.md', '../images/fig.png')).toBe(
		'/docs/images/fig.png'
	);
	expect(resolveRelativeImagePath('/docs/notes/a.md', 'x/../../fig.png')).toBe('/docs/fig.png');
	expect(resolveRelativeImagePath('/docs/notes/a.md', '%2e%2e/fig.png')).toBe('/docs/fig.png');
});

test('paths_inside_attached_folders_or_equal_to_attached_files_are_inside_roots', () => {
	const roots = [
		{ path: '/a/folder', kind: 'folder' as const },
		{ path: '/b/one.pdf', kind: 'file' as const }
	];
	expect(isInsideRoots('/a/folder/x/y.md', roots)).toBe(true);
	expect(isInsideRoots('/b/one.pdf', roots)).toBe(true);
	expect(isInsideRoots('/a/folderish/x.md', roots)).toBe(false);
	expect(isInsideRoots('/b/other.pdf', roots)).toBe(false);
});
