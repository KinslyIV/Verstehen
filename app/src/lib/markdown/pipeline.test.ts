import { expect, test, vi } from 'vitest';
import type { Element, Root } from 'hast';
import { sessionFileContentPrefix, sessionFileContentUrl } from '#lib/api/client.js';
import { resolveRelativeImagePath } from '#lib/files/preview.js';
import * as mathDelimiters from './math-delims.js';
import { parseDocumentMarkdown, parseMarkdown } from './pipeline.js';

vi.mock('./math-delims.js', { spy: true });

function images(tree: Root): Element[] {
	const found: Element[] = [];
	const walk = (node: Root | Element) => {
		for (const child of node.children) {
			if (child.type !== 'element') continue;
			if (child.tagName === 'img') found.push(child);
			walk(child);
		}
	};
	walk(tree);
	return found;
}

const imageUrl = (src: string) => {
	const resolved = resolveRelativeImagePath('/docs/notes/a.md', src);
	return resolved && sessionFileContentUrl('this-session', resolved);
};

test('literal_session_file_urls_are_not_rendered_as_images', () => {
	for (const session of ['other-session', 'this-session']) {
		const tree = parseDocumentMarkdown(
			`![x](/api/files/sessions/${session}/content?path=/x.png)`,
			sessionFileContentPrefix('this-session'),
			imageUrl
		);
		expect(images(tree).every((image) => !image.properties.src)).toBe(true);
	}
});

test('parent_directory_images_render_with_the_current_session_url', () => {
	const tree = parseDocumentMarkdown(
		'![fig](../images/fig.png)',
		sessionFileContentPrefix('this-session'),
		imageUrl
	);
	expect(String(images(tree)[0].properties.src)).toBe(
		sessionFileContentUrl('this-session', '/docs/images/fig.png')
	);
});

test('parse_markdown_returns_the_cached_tree_for_repeated_text', () => {
	expect(parseMarkdown('Same **text**', false)).toBe(parseMarkdown('Same **text**', false));
	expect(parseMarkdown('Same **tail', true)).toBe(parseMarkdown('Same **tail', true));
});

test('parse_markdown_keeps_streaming_and_settled_trees_apart', () => {
	const streaming = parseMarkdown('Open **bold', true);
	const settled = parseMarkdown('Open **bold', false);
	expect(streaming).not.toBe(settled);
	expect(JSON.stringify(streaming)).toContain('"strong"');
	expect(JSON.stringify(settled)).not.toContain('"strong"');
});

test('parse_markdown_transforms_math_delimiters_once_unless_already_transformed', () => {
	const transform = vi.mocked(mathDelimiters.transformSettledMathDelimiters);
	transform.mockClear();
	const raw = parseMarkdown(String.raw`Legacy \(x^2\) math`, false);
	expect(transform).toHaveBeenCalledTimes(1);
	transform.mockClear();
	const done = parseMarkdown('Legacy $$x^2$$ math', false, { mathTransformed: true });
	expect(transform).not.toHaveBeenCalled();
	expect(JSON.stringify(done)).toBe(JSON.stringify(raw));
});
