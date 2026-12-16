import { expect, test } from 'vitest';
import { teachingStepElement } from './plan-navigation.js';

test('a_step_inside_display_contents_resolves_to_the_card_that_has_a_box', () => {
	const root = document.createElement('div');
	root.innerHTML = `<div data-testid="answered-card"><div style="display: contents">
		<div style="display: contents" data-source-entry-id="old">Which stays fixed?</div></div></div>`;
	document.body.append(root);
	const target = teachingStepElement(root, { entryId: 'old' });
	expect(target?.dataset.testid).toBe('answered-card');
	expect(target!.getBoundingClientRect().height).toBeGreaterThan(0);
	root.remove();
});
