import type { Entry, ProposalOutcome } from '#lib/api/client.js';
import { modelTabs, levelName } from '#lib/models/picks.js';
import type { TerminalColors } from '#lib/code/theme.js';
import { asObject } from '#lib/questions/question-input.js';
import { parseProposalDetails } from './proposal-decision.svelte.js';

/** The saved metadata of a `propose_settings_change` call; the backend's `chat/proposals.py` shapes. */
export type SettingValue = boolean | number | string | null;
export interface ModelLabel {
	account_label: string;
	model_name: string;
	thinking_level: string | null;
}
export interface CommandLine {
	command: string;
	args: string[];
	env_names: string[];
}
/** Only the fields the change sets are present. */
export interface TerminalLook {
	font_family?: string | null;
	font_size?: number;
	bold_weight?: number;
	bright_bold?: boolean;
	ligatures?: boolean;
	colors?: TerminalColors | null;
}
export interface MathSymbolEntry {
	name: string;
	latex: string;
	aliases: string[];
}
export type Preview =
	| { kind: 'setting'; current: SettingValue; proposed: SettingValue }
	| { kind: 'model_slot'; current: ModelLabel | null; proposed: ModelLabel }
	| {
			kind: 'prompt';
			current_text: string;
			proposed_text: string;
			current_enabled: boolean;
			proposed_enabled: boolean;
	  }
	| {
			kind: 'folder_instructions';
			folder_path: string;
			current: string | null;
			proposed: string | null;
	  }
	| {
			kind: 'mcp_command';
			server_name: string;
			current: CommandLine | null;
			executable: string;
			args: string[];
			env_set: Record<string, string>;
			env_kept: string[];
			env_removed: string[];
	  }
	| {
			kind: 'mcp_selection';
			server_name: string;
			agent: string;
			current: string[];
			proposed: string[];
	  }
	| { kind: 'terminal_appearance'; current: TerminalLook; proposed: TerminalLook }
	| { kind: 'math_symbol'; current: MathSymbolEntry | null; proposed: MathSymbolEntry | null };
export interface ProposalItem {
	id: string;
	change: { type: string; setting?: string; slot?: string; path?: string; folder_id?: string };
	preview: Preview;
}
export interface Proposal {
	summary: string;
	items: ProposalItem[];
}
export type OutcomeItem = ProposalOutcome['items'][number];

const previewKinds = [
	'setting',
	'model_slot',
	'prompt',
	'folder_instructions',
	'mcp_command',
	'mcp_selection',
	'terminal_appearance',
	'math_symbol'
];

/** The proposal in a tool result's details; undefined when any item cannot be shown. */
export function parseProposal(details: unknown): Proposal | undefined {
	return parseProposalDetails<Proposal>(asObject(details), (item) => {
		const parsed = asObject(item);
		const kind = asObject(parsed?.preview)?.kind;
		return (
			typeof parsed?.id === 'string' &&
			typeof asObject(parsed.change)?.type === 'string' &&
			typeof kind === 'string' &&
			previewKinds.includes(kind)
		);
	});
}

/** Each decided proposal's saved outcome marker, by the proposing tool call's id. */
export function proposalOutcomes(entries: Entry[]): Map<string, ProposalOutcome> {
	return new Map(
		entries.flatMap((entry) => {
			if (
				entry.kind !== 'marker' ||
				![
					'settings-proposal-outcome',
					'graph-proposal-outcome',
					'syllabus-proposal-outcome'
				].includes(entry.marker_type)
			)
				return [];
			const details = asObject(entry.details);
			if (typeof details?.tool_call_id !== 'string' || !Array.isArray(details.items)) return [];
			return [[details.tool_call_id, details as unknown as ProposalOutcome] as const];
		})
	);
}

const settingLabels: Record<string, string> = {
	quizzing: 'Quizzing',
	'graph.enabled': 'Extraction',
	'graph.rendering': 'Graph rendering',
	'graph.extraction_chunk_tokens': 'Extraction chunk budget',
	'agent.graph_tools': 'Graph tools',
	compaction_limit: 'Compaction limit',
	'tools.research': 'Tool · research',
	'tools.demo': 'Tool · demo',
	'tools.visual': 'Tool · visual',
	'tools.pdf': 'Tool · pdf',
	search_engine: 'Search engine',
	worker_request_concurrency: 'Concurrent worker requests'
};
const valueLabels: Record<string, Record<string, string>> = {
	quizzing: { choice: 'Multiple choice', free: 'Free recall', both: 'Both' },
	search_engine: { native: 'Native', tavily: 'Tavily', brave: 'Brave Search' }
};

export function settingValueText(setting: string | undefined, value: unknown): string {
	if (value === null || value === undefined) return 'Default';
	if (typeof value === 'boolean') return value ? 'On' : 'Off';
	return valueLabels[setting ?? '']?.[String(value)] ?? String(value);
}

export function slotLabel(slot: string | undefined): string {
	return modelTabs.find((tab) => tab.key === slot)?.label ?? slot ?? '';
}

export function modelText(label: ModelLabel | null): string {
	if (!label) return 'Not set';
	const level = label.thinking_level ? levelName(label.thinking_level) : 'No thinking level';
	return `${label.account_label} · ${label.model_name} · ${level}`;
}

export function itemTitle({ change, preview }: ProposalItem): string {
	switch (preview.kind) {
		case 'setting':
			return settingLabels[change.setting ?? ''] ?? change.setting ?? 'Setting';
		case 'model_slot':
			return `${slotLabel(change.slot)} model`;
		case 'prompt':
			return change.type === 'prompt_switch'
				? `Prompt override ${preview.proposed_enabled ? 'on' : 'off'}: ${change.path}`
				: `New prompt text: ${change.path}`;
		case 'folder_instructions':
			if (preview.current && preview.proposed)
				return `Update folder instructions: ${preview.folder_path}`;
			if (preview.proposed) return `Set folder instructions: ${preview.folder_path}`;
			return `Clear folder instructions: ${preview.folder_path}`;
		case 'mcp_command':
			return `${preview.current ? 'Edit' : 'Add'} MCP server: ${preview.server_name}`;
		case 'mcp_selection':
			return `MCP tools: ${preview.server_name} for ${preview.agent}`;
		case 'terminal_appearance':
			return 'Terminal appearance';
		case 'math_symbol':
			if (preview.current && preview.proposed)
				return `Update math symbol: ${preview.proposed.name}`;
			if (preview.proposed) return `Add math symbol: ${preview.proposed.name}`;
			return `Remove math symbol: ${preview.current?.name ?? ''}`;
	}
}

export function terminalFontText(family: string | null): string {
	return family ?? 'System default';
}

export function toolList(tools: string[]): string {
	return tools.length ? tools.join(', ') : 'none';
}

/** A shell-like rendering that keeps every argument's boundaries visible. */
export function commandText(command: string, args: string[]): string {
	return [command, ...args]
		.map((part) => (/^[\w@%+=:,./-]+$/.test(part) ? part : JSON.stringify(part)))
		.join(' ');
}

/** A stale item's `current` value as short labelled lines; long prompt text is returned apart. */
export function staleText(
	item: ProposalItem,
	current: unknown
): { lines: string[]; text?: string } {
	const { change, preview } = item;
	const value = asObject(current);
	switch (preview.kind) {
		case 'setting':
			return { lines: [`Now: ${settingValueText(change.setting, current)}`] };
		case 'model_slot': {
			if (!value) return { lines: ['Now: Not set'] };
			const level = typeof value.thinking_level === 'string' ? value.thinking_level : null;
			return {
				lines: [
					`Now: account ${String(value.account)} · ${String(value.model)} · ${level ? levelName(level) : 'No thinking level'}`
				]
			};
		}
		case 'prompt': {
			const override = value?.has_override ? 'saved override' : 'no saved override';
			return {
				lines: [`Now: override ${value?.enabled ? 'on' : 'off'}, ${override}`],
				text: typeof value?.text === 'string' ? value.text : undefined
			};
		}
		case 'folder_instructions': {
			if (value?.deleted) return { lines: ['Now: the folder no longer exists'] };
			const text = typeof value?.instructions === 'string' ? value.instructions : undefined;
			return {
				lines: [text !== undefined ? 'Now: custom instructions' : 'Now: no instructions'],
				text
			};
		}
		case 'terminal_appearance':
			return { lines: staleTerminalLines(value) };
		case 'math_symbol':
			return { lines: staleMathSymbolLines(value) };
		default:
			return { lines: staleServerLines(value, preview) };
	}
}

function staleServerLines(value: Record<string, unknown> | undefined, preview: Preview): string[] {
	if (!value) return ['Now: the server no longer exists'];
	if ('executable' in value)
		return [
			typeof value.executable === 'string'
				? `The command now runs ${value.executable}`
				: 'The executable is no longer found'
		];
	const strings = (list: unknown) => (Array.isArray(list) ? list.map(String) : []);
	const lines = [
		`Changed: ${strings(value.changed).join(', ')}`,
		`Now: ${commandText(String(value.command), strings(value.args))}`,
		`Environment variables: ${toolList(strings(value.env_names))}`
	];
	if (preview.kind === 'mcp_selection')
		lines.push(
			`Tools for ${preview.agent}: ${toolList(strings(asObject(value.selections)?.[preview.agent]))}`
		);
	return lines;
}

function staleTerminalLines(value: Record<string, unknown> | undefined): string[] {
	const lines: string[] = [];
	if (value && 'font_family' in value)
		lines.push(`Font now: ${terminalFontText(value.font_family as string | null)}`);
	if (value && 'font_size' in value) lines.push(`Size now: ${String(value.font_size)} px`);
	if (value && 'bold_weight' in value) lines.push(`Bold weight now: ${String(value.bold_weight)}`);
	if (value && 'bright_bold' in value)
		lines.push(`Bright colors for bold text now: ${value.bright_bold ? 'On' : 'Off'}`);
	if (value && 'ligatures' in value) lines.push(`Ligatures now: ${value.ligatures ? 'On' : 'Off'}`);
	if (value && 'colors' in value)
		lines.push(`Colors now: ${value.colors ? 'custom' : 'the Verstehen theme'}`);
	return lines;
}

function staleMathSymbolLines(value: Record<string, unknown> | undefined): string[] {
	if (!value) return ['Now: not saved'];
	const aliases = Array.isArray(value.aliases) ? value.aliases.map(String) : [];
	const suffix = aliases.length ? ` (${aliases.join(', ')})` : '';
	return [`Now: ${String(value.name)} (${String(value.latex)})${suffix}`];
}
