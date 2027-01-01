import { afterEach, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { LessonDemoPlacement } from './lesson-demo-placement.svelte.js';

const key = 'verstehen-lesson-demos-in';

afterEach(async () => {
	localStorage.removeItem(key);
	await page.viewport(1280, 800);
});

test('lesson_demos_show_in_the_conversation_by_default_and_the_choice_is_kept_per_device', () => {
	const placement = new LessonDemoPlacement();
	expect(placement.choice).toBe('conversation');
	placement.set('panel');
	expect(new LessonDemoPlacement().choice).toBe('panel');
	placement.set('conversation');
	expect(localStorage.getItem(key)).toBeNull();
	expect(new LessonDemoPlacement().choice).toBe('conversation');
});

test('a_phone_always_shows_lesson_demos_in_the_conversation_but_keeps_the_choice', async () => {
	const placement = new LessonDemoPlacement();
	placement.set('panel');
	expect(placement.effective).toBe('panel');
	await page.viewport(400, 800);
	await expect.poll(() => placement.effective).toBe('conversation');
	expect(placement.choice).toBe('panel');
});
