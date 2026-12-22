import { expect, test } from 'vitest';
import type { ModelCatalog, ModelPick } from '#lib/api/client.js';
import { canBeDefault, modelTabs, pickServes, setupStage, tabAccounts } from './picks.js';
import { testCatalog, testCodexAccount } from './test-fixtures.js';

const antigravity = {
	account: {
		id: 'antigravity',
		kind: 'antigravity',
		label: 'Google Antigravity',
		state: 'ready',
		session_kinds: null
	},
	models: [
		{
			id: 'gemini-4-neon',
			name: 'Gemini 4 Neon',
			thinking_levels: ['low', 'high'],
			default_thinking_level: 'low',
			priced: false,
			accepts_images: true
		}
	]
} satisfies ModelCatalog['accounts'][number];
const restricted = {
	...antigravity,
	account: {
		...antigravity.account,
		id: 'restricted',
		label: 'Restricted',
		session_kinds: ['chat', 'teach', 'practice']
	}
} satisfies ModelCatalog['accounts'][number];
const catalog: ModelCatalog = {
	...testCatalog,
	accounts: [...testCatalog.accounts, antigravity]
};
const agy: ModelPick = { account: 'antigravity', model: 'gemini-4-neon', thinking_level: 'low' };
const fake: ModelPick = { account: 'fake', model: 'fake', thinking_level: 'low' };
const ids = (accounts: { account: { id: string } }[]) => accounts.map((item) => item.account.id);

test('antigravity_is_listed_for_main_cheap_and_vision_in_lessons_chat_and_settings', () => {
	expect(ids(tabAccounts(catalog, 'strong', 'chat'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'strong', 'teach'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'strong', 'practice'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'strong'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'cheap', 'chat'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'vision', 'chat'))).toEqual(['fake', 'antigravity']);
});

test('an_antigravity_pick_serves_lessons_and_chat_and_can_be_the_default', () => {
	expect(pickServes(catalog, agy, 'chat')).toBe(true);
	expect(pickServes(catalog, agy, 'teach')).toBe(true);
	expect(pickServes(catalog, agy, 'practice')).toBe(true);
	expect(pickServes(catalog, fake, 'teach')).toBe(true);
	expect(pickServes(catalog, null, 'teach')).toBe(true);
	expect(canBeDefault(catalog, agy)).toBe(true);
	expect(canBeDefault(catalog, fake)).toBe(true);
});

test('antigravity_alone_finishes_model_setup_while_restricted_accounts_do_not', () => {
	expect(setupStage(catalog)).toBe('models');
	expect(setupStage({ slots: {}, accounts: [antigravity] })).toBe('models');
	expect(setupStage({ slots: {}, accounts: [restricted] })).toBe('connect');
	expect(
		setupStage({ slots: {}, accounts: [{ ...restricted, refresh_error: 'unreachable' }] })
	).toBe('failed');
});

test('codex_serves_every_slot_and_session_kind_and_finishes_setup_alone', () => {
	const alone: ModelCatalog = { slots: {}, accounts: [testCodexAccount] };
	const pick: ModelPick = { account: 'codex', model: 'gpt-fake', thinking_level: 'medium' };
	for (const { key } of modelTabs) expect(ids(tabAccounts(alone, key, 'teach'))).toEqual(['codex']);
	for (const kind of ['teach', 'practice', 'chat'] as const)
		expect(pickServes(alone, pick, kind)).toBe(true);
	expect(canBeDefault(alone, pick)).toBe(true);
	expect(setupStage(alone)).toBe('models');
});
