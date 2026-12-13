import type {
	Account,
	CatalogModel,
	ModelCatalog,
	ModelPick,
	ModelSlots,
	SessionKind
} from '#lib/api/client.js';

export type ModelTab = 'strong' | 'cheap' | 'vision';
export const modelTabs = [
	{ key: 'strong', label: 'Main' },
	{ key: 'cheap', label: 'Cheap' },
	{ key: 'vision', label: 'Vision' }
] as const;
export function modelFor(catalog: ModelCatalog | undefined, pick: ModelPick | null | undefined) {
	return catalog?.accounts
		.find((item) => item.account.id === pick?.account)
		?.models.find((model) => model.id === pick?.model);
}
/** Whether the pick's model (default: the main slot) takes images; true until the catalog says no. */
export function acceptsImages(catalog: ModelCatalog | undefined, pick?: ModelPick | null): boolean {
	return modelFor(catalog, pick ?? catalog?.slots.strong)?.accepts_images ?? true;
}
export function pickModel(
	account: string,
	model: CatalogModel,
	previous?: ModelPick | null
): ModelPick {
	const level = previous?.thinking_level;
	return {
		account,
		model: model.id,
		thinking_level:
			level && model.thinking_levels?.includes(level)
				? level
				: (model.default_thinking_level ?? null)
	};
}
export function cycleLevel(pick: ModelPick, model: CatalogModel): ModelPick {
	const levels = model.thinking_levels ?? [];
	if (!levels.length) return pick;
	const index = pick.thinking_level ? levels.indexOf(pick.thinking_level) : -1;
	return { ...pick, thinking_level: levels[(index + 1) % levels.length] };
}
export const levelName = (level: string): string => `${level[0].toUpperCase()}${level.slice(1)}`;
export function modelLabel(catalog: ModelCatalog | undefined, pick?: ModelPick | null): string {
	if (!pick) return 'Choose model';
	const name = modelFor(catalog, pick)?.name ?? pick.model;
	const level = pick.thinking_level;
	return level ? `${name} · ${levelName(level)}` : name;
}
/** An account usable for background workers as well as sessions. */
export const unrestricted = (account: Account): boolean => !account.session_kinds;
/** The accounts a menu tab lists: Main in a session also lists those that serve its kind. */
export function tabAccounts(catalog: ModelCatalog, tab: ModelTab, kind?: SessionKind) {
	return catalog.accounts.filter(
		({ account }) =>
			unrestricted(account) ||
			(tab === 'strong' && (!kind || !!account.session_kinds?.includes(kind)))
	);
}
export function pickServes(
	catalog: ModelCatalog | undefined,
	pick: ModelPick | null | undefined,
	kind: SessionKind
): boolean {
	const account = catalog?.accounts.find((item) => item.account.id === pick?.account)?.account;
	return !account || unrestricted(account) || !!account.session_kinds?.includes(kind);
}
export function canBeDefault(catalog: ModelCatalog | undefined, pick?: ModelPick | null): boolean {
	const account = catalog?.accounts.find((item) => item.account.id === pick?.account)?.account;
	return !account || unrestricted(account) || !!account.session_kinds?.includes('teach');
}
export function setupStage(
	catalog: ModelCatalog | undefined,
	settled = true
): 'loading' | 'failed' | 'connect' | 'models' {
	if (!catalog) return 'loading';
	if (catalog.accounts.some((item) => unrestricted(item.account) && item.models.length > 0))
		return 'models';
	if (catalog.accounts.some((item) => item.refresh_error)) return 'failed';
	return settled ? 'connect' : 'loading';
}
export function slotsComplete(slots: ModelSlots): boolean {
	return modelTabs.every((tab) => !!slots[tab.key]);
}
