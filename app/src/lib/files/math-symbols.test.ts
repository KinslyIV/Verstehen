import katex from 'katex';
import { expect, test } from 'vitest';
import { mathSymbols, searchMathSymbols } from './math-symbols.js';

const first = (query: string) => searchMathSymbols(query)[0]?.latex;

test('every_symbol_renders_with_katex', () => {
	for (const { latex } of mathSymbols)
		expect(() => katex.renderToString(latex, { throwOnError: true })).not.toThrow();
});

test('a_name_finds_its_symbol_first', () => {
	expect(first('alpha')).toBe('\\alpha');
	expect(first('Infinity')).toBe('\\infty');
	expect(first('element of')).toBe('\\in');
	expect(first('transpose')).toBe('^\\top');
	expect(first('partial derivative')).toBe('\\partial');
});

test('a_latex_command_matches_with_or_without_its_backslash', () => {
	expect(first('\\nabla')).toBe('\\nabla');
	expect(first('nabla')).toBe('\\nabla');
	expect(first('\\mathbb{E}')).toBe('\\mathbb{E}');
	expect(first('mathbb R')).toBe('\\mathbb{R}');
	expect(first('\\infty')).toBe('\\infty');
});

test('exact_commands_preserve_case_and_names_outrank_aliases', () => {
	expect(first('\\Sigma')).toBe('\\Sigma');
	expect(first('sigma')).toBe('\\sigma');
	expect(first('Delta')).toBe('\\Delta');
	expect(first('\\Rightarrow')).toBe('\\Rightarrow');
	expect(first('implies')).toBe('\\Rightarrow');
	expect(first('maps to')).toBe('\\mapsto');
});

test('machine_learning_terms_and_synonyms_find_their_symbol', () => {
	expect(first('gradient')).toBe('\\nabla');
	expect(first('learning rate')).toBe('\\eta');
	expect(first('expectation')).toBe('\\mathbb{E}');
	expect(first('expected value')).toBe('\\mathbb{E}');
	expect(first('standard deviation')).toBe('\\sigma');
	expect(first('real numbers')).toBe('\\mathbb{R}');
	expect(first('reals')).toBe('\\mathbb{R}');
	expect(first('belongs to')).toBe('\\in');
});

test('exact_matches_rank_before_prefixes_and_substrings', () => {
	expect(searchMathSymbols('eta').map((s) => s.latex)).toEqual(
		expect.arrayContaining(['\\eta', '\\zeta', '\\beta', '\\theta'])
	);
	expect(first('eta')).toBe('\\eta');
	expect(first('grad')).toBe('\\nabla');
	expect(searchMathSymbols('rate')[0].latex).toBe('\\eta');
});

test('an_empty_query_lists_every_symbol_and_nonsense_finds_none', () => {
	expect(searchMathSymbols('  ')).toHaveLength(mathSymbols.length);
	expect(searchMathSymbols('zzqx')).toEqual([]);
});

test('custom_symbols_are_searchable_and_override_matching_built_in_latex', () => {
	const custom = [
		{ name: 'entails', latex: '\\models', aliases: ['semantic entailment', 'models'] },
		{ name: 'step size', latex: '\\eta', aliases: ['custom lr'] }
	];
	expect(searchMathSymbols('semantic entailment', custom)[0]?.latex).toBe('\\models');
	expect(searchMathSymbols('\\models', custom)[0]?.name).toBe('entails');
	expect(searchMathSymbols('custom lr', custom)[0]?.latex).toBe('\\eta');
	expect(searchMathSymbols('', custom).filter((s) => s.latex === '\\eta')).toHaveLength(1);
});
