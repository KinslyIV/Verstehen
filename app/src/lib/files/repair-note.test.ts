import { expect, test } from 'vitest';
import { repairNote } from './repair-note.js';

const IMAGE = 'Histograms%2C%20Contrast%20etc.assets/20261227-222222-6bd39e-image.png';
const FIXED = 'Histograms,%20Contrast%20etc.assets/20261227-222222-6bd39e-image.png';

test('blank_line_placeholders_and_image_links_are_repaired', () => {
	expect(
		repairNote(
			`### Helligkeit\n\n![1.00](${IMAGE})\n\n<br />\n\n* Belichtung\n\n<br />\n\n### Kontrast\n`
		)
	).toBe(`### Helligkeit\n\n![](${FIXED})\n\n* Belichtung\n\n### Kontrast\n`);
});

test.each([
	['a resized image keeps its ratio', `![0.50](${IMAGE})`, `![0.50](${FIXED})`],
	['an empty quote line', '> a\n>\n> <br />\n>\n> b', '> a\n>\n>\n>\n> b'],
	['gaps beside a break in a heading', '## A<br />B\n\n<br />\n\nText\n', '## A<br />B\n\nText\n'],
	['a gap between bullet lists', '* a\n\n<br />\n\n* b\n', '* a\n\n* b\n'],
	['Windows line endings', 'a\r\n\r\n<br />\r\n\r\nb\r\n', 'a\r\n\r\nb\r\n'],
	[
		'an empty table cell',
		'| a | <br /> |\n| - | - |\n| <br /> | b |',
		'| a |  |\n| - | - |\n|  | b |'
	],
	['a byte order mark', '\uFEFF<br />\n\nHello', '\uFEFFHello'],
	['a byte order mark with CRLF', '\uFEFFa\r\n\r\n<br />\r\n\r\nb', '\uFEFFa\r\n\r\nb'],
	[
		'two dollar signs',
		'![1.00](%245-%2410.assets/20261227-222222-6bd39e-image.png)',
		'![](\\$5-\\$10.assets/20261227-222222-6bd39e-image.png)'
	]
])('repairs %s', (_name, before, after) => {
	expect(repairNote(before)).toBe(after);
	expect(repairNote(after)).toBe(after);
});

test.each([
	['code', '```html\n\n<br />\n\n```\n'],
	['a longer fence', `\`\`\`\`md\n\`\`\`\n<br />\n![1.00](${IMAGE})\n\`\`\`\`\n`],
	['indented code', 'a\n\n    <br />\n\nb\n'],
	['code in a list', '- ```html\n  <br />\n  ```\n'],
	['code with Windows line endings', `\`\`\`md\r\n<br />\r\n![1.00](${IMAGE})\r\n\`\`\`\r\n`],
	['inline code', `Use \`![1.00](${IMAGE})\` here\n`],
	['properties', '---\nnote: |\n  a\n\n  <br />\n\n  b\n---\n\ntext\n'],
	['an empty task', '- [x] <br />\n- [ ] a\n'],
	['a line break inside text', 'a<br />b\n'],
	['an image Verstehen did not save', '![1.00](pics/a%2Cb.png)\n'],
	['Obsidian syntax', '---\ntags: [a]\n---\n\n[[A|b]] ![[c.png]]\n\n> [!note] T\n> b\n'],
	['an empty bullet', '* a\n* <br />\n* b\n'],
	['an empty first nested bullet', '- Parent\n  - <br />\n  - Child\n'],
	['a break in a heading', '## **Step 1**<br />Read the chapter\n'],
	['a break in a table cell', '| a |\n| - |\n| **b**<br />c |\n'],
	['two gaps between numbered lists', '1. A\n\n<br />\n\n<br />\n\n1. B\n'],
	['a gap between nested numbered lists', '- P\n\n  1. A\n\n  <br />\n\n  1. B\n'],
	['a gap between numbered lists', '1. A\n2. B\n\n<br />\n\n1. C\n2. D\n'],
	['a gap that keeps code out of a list', '* a\n\n<br />\n\n      code\n'],
	['an empty bullet holding others', '* <br />\n\n  * nested\n* b\n'],
	['properties after a byte order mark', '\uFEFF---\na: |\n\n  <br />\n---\n']
])('leaves %s alone', (_name, text) => {
	expect(repairNote(text)).toBe(text);
});
