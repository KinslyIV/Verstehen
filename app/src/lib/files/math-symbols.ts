export type MathSymbol = {
	name: string;
	latex: string;
	aliases: readonly string[];
};

const symbol = (name: string, latex: string, ...aliases: string[]): MathSymbol => ({
	name,
	latex,
	aliases
});

export const mathSymbols: readonly MathSymbol[] = [
	symbol('alpha', '\\alpha', 'significance level', 'step size'),
	symbol('beta', '\\beta', 'coefficient', 'momentum'),
	symbol('gamma', '\\gamma', 'discount factor'),
	symbol('delta', '\\delta', 'small change', 'error term'),
	symbol('epsilon', '\\epsilon', 'small number', 'tolerance'),
	symbol('epsilon (variant)', '\\varepsilon', 'noise', 'error'),
	symbol('zeta', '\\zeta'),
	symbol('eta', '\\eta', 'learning rate'),
	symbol('theta', '\\theta', 'parameters', 'weights', 'angle'),
	symbol('kappa', '\\kappa', 'curvature'),
	symbol('lambda', '\\lambda', 'regularization', 'eigenvalue'),
	symbol('mu', '\\mu', 'mean', 'average'),
	symbol('nu', '\\nu', 'frequency'),
	symbol('xi', '\\xi'),
	symbol('pi', '\\pi', 'policy'),
	symbol('rho', '\\rho', 'correlation', 'density'),
	symbol('sigma', '\\sigma', 'standard deviation', 'sigmoid', 'std'),
	symbol('tau', '\\tau', 'temperature', 'time constant'),
	symbol('phi', '\\phi', 'feature map', 'golden ratio'),
	symbol('chi', '\\chi', 'chi squared'),
	symbol('psi', '\\psi', 'wave function'),
	symbol('omega', '\\omega', 'angular frequency'),
	symbol('Gamma', '\\Gamma', 'gamma function'),
	symbol('Delta', '\\Delta', 'change', 'difference', 'increment'),
	symbol('Theta', '\\Theta', 'big theta'),
	symbol('Lambda', '\\Lambda', 'eigenvalue matrix'),
	symbol('Sigma', '\\Sigma', 'covariance matrix'),
	symbol('Pi', '\\Pi'),
	symbol('Phi', '\\Phi', 'normal cdf'),
	symbol('Psi', '\\Psi'),
	symbol('Omega', '\\Omega', 'sample space', 'big omega'),
	symbol('sum', '\\sum', 'summation', 'sigma sum', 'total'),
	symbol('product', '\\prod', 'prod'),
	symbol('integral', '\\int', 'integrate', 'area under curve'),
	symbol('partial derivative', '\\partial', 'partial', 'del'),
	symbol('nabla', '\\nabla', 'gradient', 'grad', 'del operator'),
	symbol('infinity', '\\infty', 'infty', 'infinite', 'unbounded'),
	symbol('limit', '\\lim', 'lim', 'tends to'),
	symbol('square root', '\\sqrt{x}', 'sqrt', 'root'),
	symbol('fraction', '\\frac{a}{b}', 'frac', 'divide', 'ratio'),
	symbol('times', '\\times', 'multiply', 'cross product'),
	symbol('dot', '\\cdot', 'cdot', 'dot product', 'multiply'),
	symbol('elementwise product', '\\odot', 'hadamard product', 'odot'),
	symbol('tensor product', '\\otimes', 'outer product', 'kronecker'),
	symbol('plus or minus', '\\pm', 'pm', 'plus minus'),
	symbol('less or equal', '\\leq', 'le', 'at most'),
	symbol('greater or equal', '\\geq', 'ge', 'at least'),
	symbol('not equal', '\\neq', 'ne', 'different'),
	symbol('approximately', '\\approx', 'approx', 'about'),
	symbol('equivalent', '\\equiv', 'identical', 'defined as'),
	symbol('proportional to', '\\propto', 'propto'),
	symbol('distributed as', '\\sim', 'sim', 'sampled from', 'similar'),
	symbol('given', '\\mid', 'mid', 'conditional', 'such that'),
	symbol('right arrow', '\\rightarrow', 'to', 'maps to', 'tends to', 'implies'),
	symbol('left arrow', '\\leftarrow', 'gets', 'assignment', 'update'),
	symbol('implies', '\\Rightarrow', 'then'),
	symbol('if and only if', '\\Leftrightarrow', 'iff', 'equivalent'),
	symbol('maps to', '\\mapsto', 'mapsto'),
	symbol('element of', '\\in', 'in', 'member of', 'belongs to'),
	symbol('not element of', '\\notin', 'notin', 'not in'),
	symbol('subset', '\\subset', 'proper subset'),
	symbol('subset or equal', '\\subseteq', 'subseteq'),
	symbol('union', '\\cup', 'cup', 'or'),
	symbol('intersection', '\\cap', 'cap', 'and'),
	symbol('set minus', '\\setminus', 'difference', 'without'),
	symbol('empty set', '\\emptyset', 'emptyset', 'null set'),
	symbol('for all', '\\forall', 'forall', 'every'),
	symbol('there exists', '\\exists', 'exists', 'some'),
	symbol('real numbers', '\\mathbb{R}', 'reals', 'R'),
	symbol('natural numbers', '\\mathbb{N}', 'naturals', 'N'),
	symbol('integers', '\\mathbb{Z}', 'Z'),
	symbol('rational numbers', '\\mathbb{Q}', 'rationals', 'Q'),
	symbol('complex numbers', '\\mathbb{C}', 'complex', 'C'),
	symbol('expectation', '\\mathbb{E}', 'expected value', 'mean', 'E'),
	symbol('probability', '\\mathbb{P}', 'P'),
	symbol('loss', '\\mathcal{L}', 'loss function', 'lagrangian'),
	symbol('normal distribution', '\\mathcal{N}', 'gaussian'),
	symbol('script l', '\\ell', 'ell', 'loss', 'log likelihood'),
	symbol('transpose', '^\\top', 'top', 'T'),
	symbol('hat', '\\hat{y}', 'prediction', 'estimate'),
	symbol('bar', '\\bar{x}', 'sample mean', 'overline'),
	symbol('norm', '\\lVert x \\rVert', 'magnitude', 'length', 'lVert'),
	symbol('logarithm', '\\log', 'log', 'ln'),
	symbol('exponential', '\\exp', 'exp', 'e to the'),
	symbol('arg min', '\\arg\\min', 'argmin', 'minimizer'),
	symbol('arg max', '\\arg\\max', 'argmax', 'maximizer')
];

/** Lowercases and drops LaTeX punctuation, so `\mathbb{E}` reads as `mathbb e`. */
const normalize = (text: string) =>
	text
		.toLowerCase()
		.replace(/[\\^{}\s]+/g, ' ')
		.trim();

/** Lower is better: an exact term first, then a term or word prefix, then any substring. */
function rank(symbol: MathSymbol, query: string, command: string): number | undefined {
	if (symbol.latex === command) return -2;
	if (normalize(symbol.name) === query) return -1;
	const terms = [symbol.name, symbol.latex, ...symbol.aliases].map(normalize);
	if (terms.includes(query)) return 0;
	if (terms.some((term) => term.startsWith(query))) return 1;
	if (terms.some((term) => term.split(' ').some((word) => word.startsWith(query)))) return 2;
	if (terms.some((term) => term.includes(query))) return 3;
	return undefined;
}

/** Built-in symbols merged with custom entries; matching `latex` overrides the built-in entry. */
export function allMathSymbols(custom: readonly MathSymbol[] = []): MathSymbol[] {
	if (!custom.length) return [...mathSymbols];
	const byLatex = new Map<string, MathSymbol>();
	for (const entry of mathSymbols) byLatex.set(entry.latex, entry);
	for (const entry of custom) byLatex.set(entry.latex, entry);
	return [...byLatex.values()];
}

/** Symbols matching a name, LaTeX command (with or without `\`), or alias, best first. */
export function searchMathSymbols(query: string, custom: readonly MathSymbol[] = []): MathSymbol[] {
	const entries = allMathSymbols(custom);
	const wanted = normalize(query);
	if (!wanted) return entries;
	const command = query.trim().replace(/^\\?/, '\\');
	return entries
		.map((symbol, index) => ({ symbol, index, rank: rank(symbol, wanted, command) }))
		.filter((match) => match.rank !== undefined)
		.sort((a, b) => a.rank! - b.rank! || a.index - b.index)
		.map((match) => match.symbol);
}
