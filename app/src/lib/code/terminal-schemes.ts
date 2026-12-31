import type { TerminalColors } from './theme.js';

/** Ready-made color schemes: kitty's built-in colors, then themes from kovidgoyal/kitty-themes. */
export const TERMINAL_SCHEMES: { name: string; colors: TerminalColors }[] = [
	{
		name: 'Kitty default',
		colors: {
			background: '#000000',
			foreground: '#dddddd',
			cursor: '#cccccc',
			selection_background: '#fffacd',
			selection_foreground: '#000000',
			palette: [
				'#000000',
				'#cc0403',
				'#19cb00',
				'#cecb00',
				'#0d73cc',
				'#cb1ed1',
				'#0dcdcd',
				'#dddddd',
				'#767676',
				'#f2201f',
				'#23fd00',
				'#fffd00',
				'#1a8fff',
				'#fd28ff',
				'#14ffff',
				'#ffffff'
			]
		}
	},
	{
		name: 'Catppuccin Latte',
		colors: {
			background: '#eff1f5',
			foreground: '#4c4f69',
			cursor: '#dc8a78',
			selection_background: '#dc8a78',
			selection_foreground: '#eff1f5',
			palette: [
				'#5c5f77',
				'#d20f39',
				'#40a02b',
				'#df8e1d',
				'#1e66f5',
				'#ea76cb',
				'#179299',
				'#acb0be',
				'#6c6f85',
				'#d20f39',
				'#40a02b',
				'#df8e1d',
				'#1e66f5',
				'#ea76cb',
				'#179299',
				'#bcc0cc'
			]
		}
	},
	{
		name: 'Catppuccin Mocha',
		colors: {
			background: '#1e1e2e',
			foreground: '#cdd6f4',
			cursor: '#f5e0dc',
			selection_background: '#f5e0dc',
			selection_foreground: '#1e1e2e',
			palette: [
				'#45475a',
				'#f38ba8',
				'#a6e3a1',
				'#f9e2af',
				'#89b4fa',
				'#f5c2e7',
				'#94e2d5',
				'#bac2de',
				'#585b70',
				'#f38ba8',
				'#a6e3a1',
				'#f9e2af',
				'#89b4fa',
				'#f5c2e7',
				'#94e2d5',
				'#a6adc8'
			]
		}
	},
	{
		name: 'Dracula',
		colors: {
			background: '#282a36',
			foreground: '#f8f8f2',
			cursor: '#f8f8f2',
			selection_background: '#44475a',
			selection_foreground: '#ffffff',
			palette: [
				'#21222c',
				'#ff5555',
				'#50fa7b',
				'#f1fa8c',
				'#bd93f9',
				'#ff79c6',
				'#8be9fd',
				'#f8f8f2',
				'#6272a4',
				'#ff6e6e',
				'#69ff94',
				'#ffffa5',
				'#d6acff',
				'#ff92df',
				'#a4ffff',
				'#ffffff'
			]
		}
	},
	{
		name: 'Gruvbox Dark',
		colors: {
			background: '#282828',
			foreground: '#ebdbb2',
			cursor: '#bdae93',
			selection_background: '#d65d0e',
			selection_foreground: '#ebdbb2',
			palette: [
				'#3c3836',
				'#cc241d',
				'#98971a',
				'#d79921',
				'#458588',
				'#b16286',
				'#689d6a',
				'#a89984',
				'#928374',
				'#fb4934',
				'#b8bb26',
				'#fabd2f',
				'#83a598',
				'#d3869b',
				'#8ec07c',
				'#fbf1c7'
			]
		}
	},
	{
		name: 'Gruvbox Light',
		colors: {
			background: '#fbf1c7',
			foreground: '#3c3836',
			cursor: '#665c54',
			selection_background: '#d65d0e',
			selection_foreground: '#3c3836',
			palette: [
				'#ebdbb2',
				'#cc241d',
				'#98971a',
				'#d79921',
				'#458588',
				'#b16286',
				'#689d6a',
				'#7c6f64',
				'#928374',
				'#9d0006',
				'#79740e',
				'#b57614',
				'#076678',
				'#8f3f71',
				'#427b58',
				'#282828'
			]
		}
	},
	{
		name: 'Rosé Pine',
		colors: {
			background: '#191724',
			foreground: '#e0def4',
			cursor: '#524f67',
			selection_background: '#403d52',
			selection_foreground: '#e0def4',
			palette: [
				'#26233a',
				'#eb6f92',
				'#31748f',
				'#f6c177',
				'#9ccfd8',
				'#c4a7e7',
				'#ebbcba',
				'#e0def4',
				'#6e6a86',
				'#eb6f92',
				'#31748f',
				'#f6c177',
				'#9ccfd8',
				'#c4a7e7',
				'#ebbcba',
				'#e0def4'
			]
		}
	},
	{
		name: 'Tokyo Night',
		colors: {
			background: '#1a1b26',
			foreground: '#c0caf5',
			cursor: '#c0caf5',
			selection_background: '#283457',
			selection_foreground: '#c0caf5',
			palette: [
				'#15161e',
				'#f7768e',
				'#9ece6a',
				'#e0af68',
				'#7aa2f7',
				'#bb9af7',
				'#7dcfff',
				'#a9b1d6',
				'#414868',
				'#ff899d',
				'#9fe044',
				'#faba4a',
				'#8db0ff',
				'#c7a9ff',
				'#a4daff',
				'#c0caf5'
			]
		}
	}
];

function schemeKey(colors: TerminalColors): string {
	const { foreground, cursor, selection_background, selection_foreground, palette } = colors;
	return [foreground, cursor, selection_background, selection_foreground, ...palette].join();
}

/** The scheme these colors come from, whatever their background; undefined for custom colors. */
export function findTerminalScheme(colors: TerminalColors): string | undefined {
	const key = schemeKey(colors);
	return TERMINAL_SCHEMES.find((scheme) => schemeKey(scheme.colors) === key)?.name;
}
