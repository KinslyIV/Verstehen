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
	['an empty bullet', '* a\n* <br />\n* b', '* a\n*\n* b'],
	['an empty table cell', '| a | <br /> |\n| <br /> | b |', '| a |  |\n|  | b |']
])('repairs %s', (_name, before, after) => {
	expect(repairNote(before)).toBe(after);
});

test.each([
	['code', '```html\n\n<br />\n\n```\n'],
	['a longer fence', `\`\`\`\`md\n\`\`\`\n<br />\n![1.00](${IMAGE})\n\`\`\`\`\n`],
	['a line break inside text', 'a<br />b\n'],
	['an image Verstehen did not save', '![1.00](pics/a%2Cb.png)\n'],
	['Obsidian syntax', '---\ntags: [a]\n---\n\n[[A|b]] ![[c.png]]\n\n> [!note] T\n> b\n']
])('leaves %s alone', (_name, text) => {
	expect(repairNote(text)).toBe(text);
});
