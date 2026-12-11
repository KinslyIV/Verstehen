import { expect, test } from 'vitest';
import type { PromptSegment, PromptSegments } from '#lib/api/client.js';
import { sectionedSegments, segmentName } from './segments.js';

const segment = (path: string, shared = false): PromptSegment => ({
	path,
	source_text: `source of ${path}`,
	override_text: null,
	enabled: false,
	shared
});

test('segment_names_drop_the_number_prefix_and_extension', () => {
	expect(segmentName('teacher/20-teaching.md')).toBe('Teaching');
	expect(segmentName('system-prompt.md')).toBe('System prompt');
	expect(segmentName('shared/16-mental-model.md')).toBe('Mental model');
});

test('segment_names_drop_leading_digits_and_dashes_and_turn_dashes_into_spaces', () => {
	expect(segmentName('practice/00-base.md')).toBe('Base');
	expect(segmentName('x/05-a-b--c.md')).toBe('A b c');
	expect(segmentName('prober/10-probe-doctrine.md')).toBe('Probe doctrine');
	expect(segmentName('plain.md')).toBe('Plain');
});

test('sections_list_each_agent_then_shared_fragments_once_with_their_users', () => {
	const view: PromptSegments = {
		teacher: [
			segment('system-prompt.md', true),
			segment('teacher/20-teaching.md'),
			segment('shared/10-voice.md', true),
			segment('shared/20-question-tools.md', true)
		],
		prober: [
			segment('system-prompt.md', true),
			segment('prober/10-probe-doctrine.md'),
			segment('shared/10-voice.md', true),
			segment('shared/20-question-tools.md', true)
		],
		practice: [segment('practice/00-base.md'), segment('shared/10-voice.md', true)],
		chat: [segment('chat/00-base.md'), segment('shared/10-voice.md', true)],
		side_chat: [
			segment('side-chat/00-base.md'),
			segment('shared/10-voice.md', true),
			segment('side-chat/90-style.md')
		],
		extraction: [],
		code: [segment('code/00-base.md'), segment('shared/10-voice.md', true)]
	};
	const sections = sectionedSegments(view, true);
	expect(sections.map((section) => [section.id, section.segments.map((s) => s.path)])).toEqual([
		['teacher', ['teacher/20-teaching.md']],
		['prober', ['prober/10-probe-doctrine.md']],
		['practice', ['practice/00-base.md']],
		['chat', ['chat/00-base.md']],
		['side-chat', ['side-chat/00-base.md', 'side-chat/90-style.md']],
		['code', ['code/00-base.md']],
		['extraction', []],
		['shared', ['system-prompt.md', 'shared/10-voice.md', 'shared/20-question-tools.md']]
	]);
	expect(sections.at(-1)?.segments.map((s) => s.usage)).toEqual([
		'Used by Teacher and Prober',
		'Used by Teacher, Prober, Practice, Chat, Side Chat and Code',
		'Used by Teacher and Prober'
	]);
});

test('the_code_section_is_left_out_of_the_prompts_of_a_non_desktop_client', () => {
	const view: PromptSegments = {
		teacher: [],
		prober: [],
		practice: [],
		chat: [segment('shared/10-voice.md', true)],
		side_chat: [segment('side-chat/00-base.md'), segment('shared/10-voice.md', true)],
		extraction: [],
		code: [segment('code/00-base.md'), segment('shared/10-voice.md', true)]
	};
	const sections = sectionedSegments(view, false);
	expect(sections.map((section) => section.id)).toEqual([
		'teacher',
		'prober',
		'practice',
		'chat',
		'side-chat',
		'extraction',
		'shared'
	]);
	expect(sections.at(-1)?.segments.map((s) => s.usage)).toEqual(['Used by Chat and Side Chat']);
});

test('extraction_has_whole_lesson_and_notes_prompts_and_shows_code_sessions_only_on_desktop', () => {
	const view: PromptSegments = {
		teacher: [],
		prober: [],
		practice: [],
		chat: [],
		side_chat: [],
		code: [],
		extraction: [
			segment('extraction/10-lessons.md'),
			segment('extraction/20-notes.md'),
			segment('extraction/30-code-sessions.md')
		]
	};
	const rows = (desktop: boolean) =>
		sectionedSegments(view, desktop)
			.find((s) => s.id === 'extraction')!
			.segments.map((s) => segmentName(s.path));
	expect(rows(false)).toEqual(['Lessons', 'Notes']);
	expect(rows(true)).toEqual(['Lessons', 'Notes', 'Code sessions']);
});
