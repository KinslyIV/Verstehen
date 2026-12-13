import { expect, test } from 'vitest';
import type { ModelCatalog, ModelPick } from '#lib/api/client.js';
import { canBeDefault, pickServes, setupStage, tabAccounts } from './picks.js';
import { testCatalog } from './test-fixtures.js';

const antigravity = {
	account: {
		id: 'antigravity',
		kind: 'antigravity',
		label: 'Google Antigravity',
		state: 'ready',
		session_kinds: ['chat', 'teach', 'practice']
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
const catalog: ModelCatalog = {
	...testCatalog,
	accounts: [...testCatalog.accounts, antigravity]
};
const agy: ModelPick = { account: 'antigravity', model: 'gemini-4-neon', thinking_level: 'low' };
const fake: ModelPick = { account: 'fake', model: 'fake', thinking_level: 'low' };
const ids = (accounts: { account: { id: string } }[]) => accounts.map((item) => item.account.id);

test('antigravity_is_listed_for_main_in_lessons_chat_and_settings', () => {
	expect(ids(tabAccounts(catalog, 'strong', 'chat'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'strong', 'teach'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'strong', 'practice'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'strong'))).toEqual(['fake', 'antigravity']);
	expect(ids(tabAccounts(catalog, 'cheap', 'chat'))).toEqual(['fake']);
	expect(ids(tabAccounts(catalog, 'vision', 'chat'))).toEqual(['fake']);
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

test('antigravity_alone_does_not_finish_model_setup', () => {
	expect(setupStage(catalog)).toBe('models');
	expect(setupStage({ slots: {}, accounts: [antigravity] })).toBe('connect');
	expect(
		setupStage({ slots: {}, accounts: [{ ...antigravity, refresh_error: 'unreachable' }] })
	).toBe('failed');
});
