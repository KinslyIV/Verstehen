import { expect, test } from 'vitest';
import type { SyllabusBlockView } from '#lib/api/client.js';
import {
	buildSyllabusMermaid,
	examCountdown,
	folderSubtreeIds,
	slugifyBlockId,
	syllabusProgress,
	topologicalOrder,
	wouldCreateCycle
} from './syllabus.js';

const block = (overrides: Partial<SyllabusBlockView> = {}): SyllabusBlockView => ({
	id: 'b1',
	title: 'Block 1',
	optional: false,
	status: 'not_started',
	depends_on: [],
	objectives: [],
	session_ids: [],
	concept_ids: [],
	derived_concept_ids: [],
	resolved_concepts: [],
	resolved_sessions: [],
	...overrides
});

test('topological_order_places_prerequisites_first_and_keeps_ready_order', () => {
	const blocks = [
		block({ id: 'b3', title: 'Third', depends_on: ['b1', 'b2'] }),
		block({ id: 'b2', title: 'Second', depends_on: ['b1'] }),
		block({ id: 'b1', title: 'First' }),
		block({ id: 'b0', title: 'Independent' })
	];
	expect(topologicalOrder(blocks).map((item) => item.id)).toEqual(['b1', 'b2', 'b3', 'b0']);
});

test('syllabus_progress_counts_only_core_blocks_marked_done', () => {
	const blocks = [
		block({ id: 'a', status: 'done', optional: false }),
		block({ id: 'b', status: 'in_progress', optional: false }),
		block({ id: 'c', status: 'done', optional: true }),
		block({ id: 'd', status: 'skipped', optional: false })
	];
	expect(syllabusProgress(blocks)).toEqual({ done: 1, total: 3 });
});

test('exam_countdown_formats_future_today_and_past_dates', () => {
	const now = new Date(2026, 6, 3);
	expect(examCountdown('2026-07-15', now)).toEqual({
		label: 'Exam: Jul 15 · 12d left',
		daysLeft: 12
	});
	expect(examCountdown('2026-07-03', now)).toEqual({
		label: 'Exam: Jul 3 · Today',
		daysLeft: 0
	});
	expect(examCountdown('2026-07-01', now)).toEqual({
		label: 'Exam: Jul 1 · 2d ago',
		daysLeft: -2
	});
	expect(examCountdown(null, now)).toBeNull();
});

test('build_syllabus_mermaid_uses_safe_ids_and_dashed_optional_edges', () => {
	const blocks = [
		block({ id: 'block:1', title: 'Intro "DWH"', status: 'done' }),
		block({ id: 'block-2', title: 'Star Schema', status: 'in_progress', depends_on: ['block:1'] }),
		block({
			id: 'block-3',
			title: 'Bonus Topic',
			optional: true,
			depends_on: ['block-2']
		})
	];
	const { chart, nodeIdToBlockId } = buildSyllabusMermaid(blocks);
	expect(chart).toContain('graph TD');
	expect(chart).toContain('n0["✓ Intro \'DWH\'"]');
	expect(chart).toContain('n1["◐ Star Schema"]');
	expect(chart).toContain('n0 --> n1');
	expect(chart).toContain('n1 -.-> n2');
	expect(nodeIdToBlockId.get('n0')).toBe('block:1');
	expect(nodeIdToBlockId.get('n2')).toBe('block-3');
});

test('would_create_cycle_detects_direct_and_transitive_cycles', () => {
	const blocks = [
		block({ id: 'a' }),
		block({ id: 'b', depends_on: ['a'] }),
		block({ id: 'c', depends_on: ['b'] })
	];
	expect(wouldCreateCycle(blocks, 'a', 'a')).toBe(true);
	expect(wouldCreateCycle(blocks, 'a', 'c')).toBe(true);
	expect(wouldCreateCycle(blocks, 'c', 'a')).toBe(false);
});

test('slugify_block_id_deduplicates_existing_ids', () => {
	const existing = new Set(['dwh-basics', 'dwh-basics-2']);
	expect(slugifyBlockId('DWH Basics!', existing)).toBe('dwh-basics-3');
});

test('folder_subtree_ids_includes_descendants', () => {
	const ids = folderSubtreeIds(
		{
			version: 1,
			folders: [
				{ id: 'root', name: 'Root', parent_id: null, created_at: '2026-07-01T00:00:00Z' },
				{ id: 'child', name: 'Child', parent_id: 'root', created_at: '2026-07-01T00:00:00Z' },
				{ id: 'grand', name: 'Grand', parent_id: 'child', created_at: '2026-07-01T00:00:00Z' },
				{ id: 'other', name: 'Other', parent_id: null, created_at: '2026-07-01T00:00:00Z' }
			],
			placements: {}
		},
		'root'
	);
	expect([...ids].sort()).toEqual(['child', 'grand', 'root']);
});
