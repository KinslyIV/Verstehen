import { mount, unmount, type Component } from 'svelte';
import { SvelteSet } from 'svelte/reactivity';
import PluginBadge from './plugin-badge.svelte';
import PluginButton from './plugin-button.svelte';
import PluginDialog from './plugin-dialog.svelte';
import PluginMarkdown from './plugin-markdown.svelte';
import PluginMenu from './plugin-menu.svelte';
import PluginSelect from './plugin-select.svelte';
import PluginSettingsRows from './plugin-settings-rows.svelte';
import { highlightCode } from '#lib/markdown/code-highlight.js';
import type {
	BadgeProps,
	ButtonProps,
	CodeRun,
	DialogProps,
	MarkdownProps,
	MenuProps,
	PluginUi,
	SelectProps,
	SettingsRowsProps,
	WidgetHandle,
	WidgetOptions
} from '../types.js';

const CSS_WIDE = ['inherit', 'initial', 'unset', 'revert', 'revert-layer'];
const BUTTON_VARIANTS = [
	'default',
	'destructive',
	'outline',
	'secondary',
	'ghost',
	'link',
	'custom'
];

function checkText(value: unknown, what: string): asserts value is string {
	if (typeof value !== 'string' || !value.trim())
		throw new TypeError(`${what} must be nonblank text`);
}

function checkColor(value: unknown, what: string) {
	checkText(value, what);
	if (CSS_WIDE.includes(value.trim().toLowerCase()) || !CSS.supports('color', value))
		throw new TypeError(`${what} must be a CSS color`);
}

function checkColorState(state: unknown, what: string, nested: string[] = [], ring = false) {
	if (state === undefined) return;
	if (typeof state !== 'object' || state === null) throw new TypeError(`${what} must be an object`);
	const colorSlots = ['background', 'text', 'border', ...(ring ? ['ring'] : [])];
	for (const [slot, value] of Object.entries(state)) {
		if (nested.includes(slot)) continue;
		if (!colorSlots.includes(slot)) throw new TypeError(`Unknown ${what} slot: ${slot}`);
		checkColor(value, `${what}.${slot}`);
	}
}

function checkButton(props: ButtonProps) {
	checkText(props.label, 'label');
	if (typeof props.onClick !== 'function') throw new TypeError('onClick must be a function');
	if (props.variant !== undefined && !BUTTON_VARIANTS.includes(props.variant))
		throw new TypeError(`Unknown button variant: ${props.variant}`);
	if (props.iconOnly && !props.icon?.trim()) throw new TypeError('iconOnly needs an icon');
	const colors = props.colors;
	checkColorState(colors, 'colors', ['hover', 'active', 'focusVisible', 'disabled']);
	for (const slot of ['hover', 'active', 'disabled'] as const)
		checkColorState(colors?.[slot], `colors.${slot}`);
	checkColorState(colors?.focusVisible, 'colors.focusVisible', [], true);
}

function checkBadge(props: BadgeProps) {
	if (typeof props.text !== 'string') throw new TypeError('text must be text');
	if (props.color !== undefined) checkColor(props.color, 'color');
}

function checkMarkdown(props: MarkdownProps) {
	if (typeof props.text !== 'string') throw new TypeError('text must be text');
}

function checkSelectOptions(options: SelectProps['options'], what: string) {
	if (!Array.isArray(options)) throw new TypeError(`${what} needs options`);
	const values = new SvelteSet<string>();
	for (const option of options) {
		if (!option || typeof option.value !== 'string' || typeof option.label !== 'string')
			throw new TypeError(`${what} options need string value and label`);
		if (option.disabled !== undefined && typeof option.disabled !== 'boolean')
			throw new TypeError(`${what} option disabled must be boolean`);
		if (values.has(option.value))
			throw new TypeError(`${what} has duplicate option value: ${option.value}`);
		values.add(option.value);
	}
}

function checkSelect(props: SelectProps) {
	if (typeof props.value !== 'string') throw new TypeError('value must be text');
	if (typeof props.onValueChange !== 'function')
		throw new TypeError('onValueChange must be a function');
	if (props.variant !== undefined && props.variant !== 'field' && props.variant !== 'ghost')
		throw new TypeError(`Unknown select variant: ${props.variant}`);
	if (props.disabled !== undefined && typeof props.disabled !== 'boolean')
		throw new TypeError('disabled must be boolean');
	for (const key of [
		'placeholder',
		'id',
		'aria-label',
		'aria-labelledby',
		'aria-describedby',
		'data-testid'
	] as const) {
		if (props[key] !== undefined && typeof props[key] !== 'string')
			throw new TypeError(`${key} must be text`);
	}
	checkSelectOptions(props.options, 'Select');
}

export function checkRows(props: SettingsRowsProps) {
	if (!props || typeof props !== 'object' || !Array.isArray(props.rows))
		throw new TypeError('rows must be a list');
	const keys = new SvelteSet<string>();
	for (const row of props.rows) {
		if (!row || typeof row !== 'object') throw new TypeError('A row must be an object');
		checkText(row.key, 'A row key');
		checkText(row.label, 'A row label');
		if (keys.has(row.key)) throw new TypeError(`Duplicate row key: ${row.key}`);
		keys.add(row.key);
		if (typeof row.onChange !== 'function')
			throw new TypeError('A row onChange must be a function');
		if (row.validate !== undefined && typeof row.validate !== 'function')
			throw new TypeError('A row validate must be a function');
		if (row.disabled !== undefined && typeof row.disabled !== 'boolean')
			throw new TypeError(`Row ${row.key} disabled must be boolean`);
		if (row.description !== undefined && typeof row.description !== 'string')
			throw new TypeError(`Row ${row.key} description must be text`);
		if (!['toggle', 'text', 'dropdown', 'number', 'slider'].includes(row.type))
			throw new TypeError(`Unknown row type: ${row.type}`);
		const valueType =
			row.type === 'toggle'
				? 'boolean'
				: row.type === 'text' || row.type === 'dropdown'
					? 'string'
					: 'number';
		if (typeof row.value !== valueType || (valueType === 'number' && !Number.isFinite(row.value)))
			throw new TypeError(`Row ${row.key} needs a ${valueType} value`);
		if (row.type === 'dropdown') {
			checkSelectOptions(row.options, `Row ${row.key}`);
		} else if (row.type === 'number' || row.type === 'slider') {
			for (const bound of ['min', 'max', 'step'] as const) {
				if (
					row[bound] !== undefined &&
					(typeof row[bound] !== 'number' || !Number.isFinite(row[bound]))
				)
					throw new TypeError(`Row ${row.key} ${bound} must be a finite number`);
			}
			if (row.type === 'slider') {
				const min = row.min ?? 0;
				const max = row.max ?? 100;
				if (min > max) throw new TypeError(`Row ${row.key} min exceeds max`);
			} else if (row.min !== undefined && row.max !== undefined && row.min > row.max)
				throw new TypeError(`Row ${row.key} min exceeds max`);
			if (row.step !== undefined && row.step <= 0)
				throw new TypeError(`Row ${row.key} step must be positive`);
		}
	}
}

function checkDialog(props: DialogProps) {
	checkText(props.title, 'title');
	if (!(props.content instanceof HTMLElement) && typeof props.content !== 'function')
		throw new TypeError('content must be an element or a mount function');
}

function checkMenu(props: MenuProps) {
	if (!Array.isArray(props.items)) throw new TypeError('items must be a list');
	const keys = new SvelteSet<string>();
	for (const item of props.items) {
		checkText(item?.key, 'A menu item key');
		checkText(item.label, 'A menu item label');
		if (typeof item.onSelect !== 'function')
			throw new TypeError('A menu item onSelect must be a function');
		if (keys.has(item.key)) throw new TypeError(`Duplicate menu item key: ${item.key}`);
		keys.add(item.key);
	}
}

async function codeRuns(text: string, language: string): Promise<CodeRun[]> {
	const { lines } = await highlightCode(text, language);
	return lines.flatMap((line, index) => [
		...(index ? [{ text: '\n' }] : []),
		...line.map((token) => ({
			text: token.content,
			light: token.color ?? token.htmlStyle?.color,
			dark: token.htmlStyle?.['--shiki-dark']
		}))
	]);
}

interface MountedWidget<Props extends object> {
	component: Component<any>; // eslint-disable-line @typescript-eslint/no-explicit-any
	target: HTMLElement;
	props: Props;
	options: WidgetOptions;
	activation?: AbortSignal;
	check(props: Props): void;
	extra?: Record<string, unknown>;
	onMounted?(dismiss: () => void): void;
	onDismiss?(props: Props): void;
	onDispose?(): void;
}

/** Mounts a component over reactive props: `update` merges and re-validates; dismissal, `dispose` or
 * the abort of its own or its activation's signal unmounts it and detaches both listeners. */
function mountWidget<Props extends object>(widget: MountedWidget<Props>): WidgetHandle<Props> {
	widget.check(widget.props);
	const props = $state(widget.props);
	const signals = widget.activation
		? [widget.options.signal, widget.activation]
		: [widget.options.signal];
	let instance: Record<string, unknown> | undefined;
	const dispose = () => {
		if (!instance) return;
		const mounted = instance;
		instance = undefined;
		for (const signal of signals) signal.removeEventListener('abort', dispose);
		void unmount(mounted);
		widget.onDispose?.();
	};
	const ondismiss = () => {
		if (!instance) return;
		const current = { ...props };
		dispose();
		widget.onDismiss?.(current);
	};
	widget.onMounted?.(ondismiss);
	instance = mount(widget.component, {
		target: widget.target,
		props: { props, ondismiss, ...widget.extra }
	});
	if (signals.some((signal) => signal.aborted)) dispose();
	else for (const signal of signals) signal.addEventListener('abort', dispose, { once: true });
	return {
		update(next) {
			if (!instance) return;
			widget.check({ ...props, ...next });
			Object.assign(props, next);
		},
		dispose
	};
}

const reportFailure = (error: unknown) => console.error('Plugin callback failed', error);

function callClose(onClose?: () => void | Promise<void>): void {
	if (!onClose) return;
	try {
		void Promise.resolve(onClose()).catch(reportFailure);
	} catch (error) {
		reportFailure(error);
	}
}

function overlayHost(): HTMLElement {
	const host = document.createElement('div');
	document.body.append(host);
	return host;
}

const inertHandle = { update() {}, dispose() {} };

/** The host widgets and code colors; one built for an activation also disposes each of them when that activation ends. */
function widgetsFor(activation?: AbortSignal): PluginUi {
	const openMenus = new WeakMap<HTMLElement, () => void>();
	return {
		highlightCode: codeRuns,
		mountButton: (target, props, options) =>
			mountWidget({
				component: PluginButton,
				target,
				props,
				options,
				activation,
				check: checkButton
			}),
		mountBadge: (target, props, options) =>
			mountWidget({
				component: PluginBadge,
				target,
				props,
				options,
				activation,
				check: checkBadge
			}),
		mountSelect: (target, props, options) =>
			mountWidget({
				component: PluginSelect,
				target,
				props,
				options,
				activation,
				check: checkSelect
			}),
		mountMarkdown: (target, props, options) =>
			mountWidget({
				component: PluginMarkdown,
				target,
				props,
				options,
				activation,
				check: checkMarkdown
			}),
		mountSettingsRows: (target, props, options) =>
			mountWidget({
				component: PluginSettingsRows,
				target,
				props,
				options,
				activation,
				check: checkRows
			}),
		openDialog(props, options) {
			const target = overlayHost();
			return mountWidget({
				component: PluginDialog,
				target,
				props,
				options,
				activation,
				check: checkDialog,
				onDismiss: (latest) => callClose(latest.onClose),
				onDispose: () => target.remove()
			});
		},
		openMenu(anchor, props, options) {
			const open = openMenus.get(anchor);
			if (open) {
				open();
				return inertHandle;
			}
			const target = overlayHost();
			let dismiss = () => {};
			const handle = mountWidget({
				component: PluginMenu,
				target,
				props,
				options,
				activation,
				check: checkMenu,
				extra: { anchor },
				onMounted: (ondismiss) => (dismiss = ondismiss),
				onDismiss: (latest) => callClose(latest.onClose),
				onDispose: () => {
					openMenus.delete(anchor);
					target.remove();
				}
			});
			if (!options.signal.aborted && !activation?.aborted) openMenus.set(anchor, dismiss);
			return handle;
		}
	};
}

/** The widgets the host's own pages use. */
export const pluginUi: PluginUi = widgetsFor();

/** The widgets one plugin activation gets. */
export const createPluginUi = widgetsFor;
