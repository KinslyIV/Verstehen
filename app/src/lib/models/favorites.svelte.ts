export interface FavoriteModel {
	account: string;
	model: string;
}

const STORAGE_KEY = 'verstehen-favorite-models';

function readFavorites(): FavoriteModel[] {
	try {
		const raw = localStorage.getItem(STORAGE_KEY);
		if (!raw) return [];
		const parsed = JSON.parse(raw);
		if (!Array.isArray(parsed)) return [];
		const result: FavoriteModel[] = [];
		for (const item of parsed) {
			if (
				!item ||
				typeof item !== 'object' ||
				typeof item.account !== 'string' ||
				typeof item.model !== 'string' ||
				!item.account ||
				!item.model
			)
				continue;
			if (result.some((saved) => saved.account === item.account && saved.model === item.model))
				continue;
			result.push({ account: item.account, model: item.model });
		}
		return result;
	} catch {
		return [];
	}
}

function writeFavorites(items: FavoriteModel[]) {
	try {
		localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
	} catch {
		// Storage may be unavailable in restricted contexts.
	}
}

/** Device-local starred models shown first in the model picker. */
class FavoriteModels {
	items = $state<FavoriteModel[]>(readFavorites());

	has(account: string, model: string): boolean {
		return this.items.some((item) => item.account === account && item.model === model);
	}

	toggle(account: string, model: string): void {
		const exists = this.has(account, model);
		this.items = exists
			? this.items.filter((item) => !(item.account === account && item.model === model))
			: [...this.items, { account, model }];
		writeFavorites(this.items);
	}

	reload(): void {
		this.items = readFavorites();
	}

	clear(): void {
		this.items = [];
		try {
			localStorage.removeItem(STORAGE_KEY);
		} catch {
			// Storage may be unavailable in restricted contexts.
		}
	}
}

export const favoriteModels = new FavoriteModels();
