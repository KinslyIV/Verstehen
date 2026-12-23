import type {
	BlockCoverage,
	CoverageReport,
	FolderSyllabusView,
	ObjectiveCoverage,
	SourceOrganization,
	SyllabusBlock,
	SyllabusBlockView
} from '#lib/api/client.js';

export type BlockStatus = SyllabusBlockView['status'];
export type BlockPriority = NonNullable<SyllabusBlockView['priority']>;
export type CoverageStatus = BlockCoverage['status'];
export type TeachingStyle = NonNullable<FolderSyllabusView['teaching_style']>;

export const TEACHING_STYLE_META: Record<TeachingStyle, { label: string; description: string }> = {
	first_principles: {
		label: 'First principles',
		description: 'Bottom-up understanding from unconditional truths.'
	},
	problem_first: {
		label: 'Problem-first',
		description: 'Exam prep: start at problems and formulas; detour only on blockers.'
	}
};

export const BLOCK_STATUSES: readonly BlockStatus[] = [
	'not_started',
	'in_progress',
	'done',
	'skipped'
];

export const STATUS_META: Record<
	BlockStatus,
	{ label: string; glyph: string; badgeClass: string }
> = {
	not_started: {
		label: 'Not started',
		glyph: '○',
		badgeClass: 'border-border bg-muted/40 text-muted-foreground'
	},
	in_progress: {
		label: 'In progress',
		glyph: '◐',
		badgeClass: 'border-sky-500/40 bg-sky-500/10 text-sky-600 dark:text-sky-300'
	},
	done: {
		label: 'Done',
		glyph: '✓',
		badgeClass: 'border-success/35 bg-success/10 text-success'
	},
	skipped: {
		label: 'Skipped',
		glyph: '⊘',
		badgeClass: 'border-border border-dashed bg-muted/20 text-muted-foreground'
	}
};

export const PRIORITY_META: Record<BlockPriority, { label: string; badgeClass: string }> = {
	high: {
		label: 'High',
		badgeClass: 'border-destructive/35 bg-destructive/10 text-destructive'
	},
	medium: {
		label: 'Medium',
		badgeClass: 'border-warning/35 bg-warning/10 text-warning'
	},
	low: {
		label: 'Low',
		badgeClass: 'border-border bg-muted/40 text-muted-foreground'
	}
};

export const COVERAGE_META: Record<CoverageStatus, { label: string; badgeClass: string }> = {
	covered: {
		label: 'Covered',
		badgeClass: 'border-success/35 bg-success/10 text-success'
	},
	partial: {
		label: 'Partial',
		badgeClass: 'border-warning/35 bg-warning/10 text-warning'
	},
	missing: {
		label: 'Missing',
		badgeClass: 'border-destructive/35 bg-destructive/10 text-destructive'
	}
};

/** Orders blocks prerequisites-first while preserving declared order among ready blocks. */
export function topologicalOrder<T extends { id: string; depends_on?: string[] }>(
	blocks: readonly T[]
): T[] {
	const needs = new Map(blocks.map((block) => [block.id, new Set(block.depends_on ?? [])]));
	const remaining = [...blocks];
	const ordered: T[] = [];
	const placed = new Set<string>();
	while (remaining.length > 0) {
		const idx = remaining.findIndex((block) => {
			for (const dep of needs.get(block.id) ?? []) {
				if (!placed.has(dep)) return false;
			}
			return true;
		});
		const next = remaining.splice(idx >= 0 ? idx : 0, 1)[0];
		ordered.push(next);
		placed.add(next.id);
	}
	return ordered;
}

/** Progress across core (non-optional) blocks. */
export function syllabusProgress(blocks: readonly SyllabusBlockView[]): {
	done: number;
	total: number;
} {
	const core = blocks.filter((block) => !block.optional);
	const done = core.filter((block) => block.status === 'done').length;
	return { done, total: core.length };
}

/** Formats an ISO exam date with a compact relative countdown. */
export function examCountdown(
	examDate: string | null | undefined,
	now: Date = new Date()
): { label: string; daysLeft: number } | null {
	if (!examDate) return null;
	const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(examDate.trim());
	if (!match) return null;
	const target = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
	const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
	const daysLeft = Math.round((target.getTime() - today.getTime()) / 86_400_000);
	const dateText = target.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
	const relative =
		daysLeft === 0 ? 'Today' : daysLeft > 0 ? `${daysLeft}d left` : `${Math.abs(daysLeft)}d ago`;
	return { label: `Exam: ${dateText} · ${relative}`, daysLeft };
}

export function formatShortDate(isoDate: string | null | undefined): string | null {
	if (!isoDate) return null;
	const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
	if (!match) return isoDate;
	const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
	return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}

function escapeMermaidLabel(raw: string): string {
	const cleaned = raw.replace(/\s+/g, ' ').replaceAll('"', "'").replaceAll('`', "'").trim();
	const capped = cleaned.length > 56 ? `${cleaned.slice(0, 53)}…` : cleaned;
	return capped;
}

/** Builds a Mermaid flowchart with safe node IDs mapped back to syllabus block IDs. */
export function buildSyllabusMermaid(blocks: readonly SyllabusBlockView[]): {
	chart: string;
	nodeIdToBlockId: Map<string, string>;
} {
	const ordered = topologicalOrder(blocks);
	const blockIdToNodeId = new Map<string, string>();
	const nodeIdToBlockId = new Map<string, string>();
	const byId = new Map(ordered.map((block) => [block.id, block]));
	const lines = ['graph TD'];
	for (const [index, block] of ordered.entries()) {
		const nodeId = `n${index}`;
		blockIdToNodeId.set(block.id, nodeId);
		nodeIdToBlockId.set(nodeId, block.id);
		const glyph = STATUS_META[block.status].glyph;
		const label = escapeMermaidLabel(`${glyph} ${block.title}`);
		lines.push(`  ${nodeId}["${label}"]`);
	}
	for (const block of ordered) {
		const toId = blockIdToNodeId.get(block.id);
		if (!toId) continue;
		for (const dep of block.depends_on ?? []) {
			const fromId = blockIdToNodeId.get(dep);
			if (!fromId) continue;
			const source = byId.get(dep);
			const arrow = block.optional || source?.optional ? '-.->' : '-->';
			lines.push(`  ${fromId} ${arrow} ${toId}`);
		}
	}
	return { chart: lines.join('\n'), nodeIdToBlockId };
}

/** True when adding `candidateDepId` as a prerequisite of `blockId` would form a cycle. */
export function wouldCreateCycle(
	blocks: readonly { id: string; depends_on?: string[] }[],
	blockId: string | undefined,
	candidateDepId: string
): boolean {
	if (!blockId) return false;
	if (candidateDepId === blockId) return true;
	const byId = new Map(blocks.map((block) => [block.id, block]));
	const seen = new Set<string>();
	const stack = [candidateDepId];
	while (stack.length > 0) {
		const current = stack.pop()!;
		if (current === blockId) return true;
		if (seen.has(current)) continue;
		seen.add(current);
		for (const dep of byId.get(current)?.depends_on ?? []) stack.push(dep);
	}
	return false;
}

export function slugifyBlockId(title: string, existingIds: ReadonlySet<string>): string {
	const base =
		title
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, '-')
			.replace(/^-+|-+$/g, '')
			.slice(0, 32) || 'block';
	if (!existingIds.has(base)) return base;
	let suffix = 2;
	while (existingIds.has(`${base}-${suffix}`)) suffix += 1;
	return `${base}-${suffix}`;
}

export function toSaveBlock(block: SyllabusBlockView): SyllabusBlock {
	return {
		id: block.id,
		title: block.title,
		sources: block.sources ?? null,
		priority: block.priority ?? null,
		target_date: block.target_date ?? null,
		notes: block.notes ?? null,
		objectives: [...(block.objectives ?? [])],
		optional: block.optional,
		depends_on: [...(block.depends_on ?? [])],
		status: block.status,
		session_ids: [...(block.session_ids ?? [])],
		concept_ids: [...(block.concept_ids ?? [])]
	};
}

export function blockCoverageMap(
	coverage: CoverageReport | null | undefined
): Map<string, BlockCoverage> {
	return new Map((coverage?.blocks ?? []).map((entry) => [entry.block_id, entry]));
}

export function findObjectiveCoverage(
	blockCov: BlockCoverage | undefined,
	objective: string
): ObjectiveCoverage | undefined {
	return blockCov?.objectives?.find((item) => item.objective === objective);
}

/** Collects `folderId` and all descendant subfolder IDs. */
export function folderSubtreeIds(
	organization: SourceOrganization | undefined,
	folderId: string
): Set<string> {
	const ids = new Set<string>([folderId]);
	if (!organization) return ids;
	const children = new Map<string, string[]>();
	for (const folder of organization.folders ?? []) {
		if (!folder.parent_id) continue;
		const list = children.get(folder.parent_id) ?? [];
		list.push(folder.id);
		children.set(folder.parent_id, list);
	}
	const stack = [folderId];
	while (stack.length > 0) {
		const current = stack.pop()!;
		for (const child of children.get(current) ?? []) {
			if (!ids.has(child)) {
				ids.add(child);
				stack.push(child);
			}
		}
	}
	return ids;
}
