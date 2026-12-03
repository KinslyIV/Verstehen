import { expect, test } from 'vitest';
import { BlockSplitter, parseMarkdownIntoBlocks } from './blocks';
test('blocks_keep_fences_lists_html_and_display_math_together', () => {
	for (const text of [
		'```ts\n\nconst x = 1\n```',
		'- one\n- two',
		'<div>\n\ninside\n\n</div>',
		'$$\na\n\nb\n$$'
	]) {
		expect(parseMarkdownIntoBlocks(text).filter((block) => block.trim())).toEqual([text]);
	}
});
test('footnotes_keep_document_scope', () => {
	const text = 'A note[^one]\n\n[^one]: The note';
	expect(parseMarkdownIntoBlocks(text)).toEqual([text]);
});

const growingDocuments = [
	'# Title\n\nFirst paragraph.\n\n- a\n- b\n\n  continued\n\nAfter the list.\n\n```ts\n\nconst x = 1\n```\n\nTail',
	'Intro\n\n$$\na\n\nb\n$$\n\n<div>\n\ninside\n\n</div>\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nEnd',
	'- a\n\n  late continuation\n\n    indented code\n\n    more code\n\n> quote\n\nDone\n',
	'Text[^1]\n\nmore\n\n[^1]: note\n\nafter'
];

test('incremental_splitting_matches_a_full_split_for_every_growing_prefix', () => {
	for (const text of growingDocuments) {
		const splitter = new BlockSplitter();
		for (let end = 0; end <= text.length; end++)
			expect(splitter.split(text.slice(0, end))).toEqual(
				parseMarkdownIntoBlocks(text.slice(0, end))
			);
	}
});

test('incremental_splitting_keeps_settled_blocks_and_relexes_a_replaced_text', () => {
	const splitter = new BlockSplitter();
	const first = splitter.split('One\n\nTwo\n\nThr');
	const second = splitter.split('One\n\nTwo\n\nThree');
	expect(second.slice(0, 2)).toEqual(first.slice(0, 2));
	expect(splitter.split('Other\n\nText')).toEqual(parseMarkdownIntoBlocks('Other\n\nText'));
});
