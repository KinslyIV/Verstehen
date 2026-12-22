import React, { useState } from 'react';

const h = React.createElement;

function formatUpdatedAt(iso) {
	if (!iso) return '';
	const date = new Date(iso);
	if (Number.isNaN(date.getTime())) return '';
	return date.toLocaleString([], {
		month: 'short',
		day: 'numeric',
		hour: '2-digit',
		minute: '2-digit'
	});
}

export function DrawingsDrawer({
	open,
	busy,
	drawings,
	activeDrawing,
	onClose,
	onSaveCurrent,
	onSaveAs,
	onOpen,
	onUseTemplate,
	onDelete
}) {
	const [name, setName] = useState('');

	if (!open) return null;

	const handleSubmit = async (event) => {
		event.preventDefault();
		const saved = await onSaveAs(name);
		if (saved) setName('');
	};

	return h(
		'div',
		{
			className: 'pad-drawer-backdrop',
			onClick: (event) => {
				if (event.target === event.currentTarget) onClose();
			}
		},
		h(
			'aside',
			{
				className: 'pad-drawer',
				role: 'dialog',
				'aria-modal': 'true',
				'aria-label': 'Saved drawings'
			},
			h(
				'div',
				{ className: 'pad-drawer-header' },
				h('h2', { className: 'pad-drawer-title' }, 'Saved drawings'),
				h(
					'button',
					{
						type: 'button',
						className: 'pad-btn pad-drawer-close',
						onClick: onClose,
						'aria-label': 'Close saved drawings'
					},
					'Close'
				)
			),
			activeDrawing
				? h(
						'div',
						{ className: 'pad-drawer-active' },
						h('span', { className: 'pad-drawer-active-name' }, `Open: ${activeDrawing.name}`),
						h(
							'button',
							{
								type: 'button',
								className: 'pad-btn pad-btn-primary',
								onClick: onSaveCurrent,
								disabled: busy
							},
							'Save'
						)
					)
				: null,
			h(
				'form',
				{ className: 'pad-drawer-form', onSubmit: handleSubmit },
				h('input', {
					type: 'text',
					className: 'pad-input',
					placeholder: 'Drawing or template name',
					'aria-label': 'Drawing or template name',
					value: name,
					onChange: (event) => setName(event.target.value),
					maxLength: 120,
					disabled: busy
				}),
				h(
					'button',
					{
						type: 'submit',
						className: 'pad-btn pad-btn-primary',
						disabled: busy
					},
					'Save as'
				)
			),
			h(
				'div',
				{ className: 'pad-drawer-list' },
				drawings.length === 0
					? h(
							'p',
							{ className: 'pad-drawer-empty' },
							'No saved drawings yet. Save your canvas here to reopen it later or reuse it as a template.'
						)
					: drawings.map((item) =>
							h(
								'div',
								{
									key: item.id,
									className:
										activeDrawing?.id === item.id
											? 'pad-drawing-row pad-drawing-row-active'
											: 'pad-drawing-row'
								},
								h(
									'div',
									{ className: 'pad-drawing-meta' },
									h('span', { className: 'pad-drawing-name' }, item.name),
									h(
										'span',
										{ className: 'pad-drawing-sub' },
										`${item.elementCount} ${item.elementCount === 1 ? 'item' : 'items'}${
											formatUpdatedAt(item.updatedAt) ? ` · ${formatUpdatedAt(item.updatedAt)}` : ''
										}`
									)
								),
								h(
									'div',
									{ className: 'pad-drawing-actions' },
									h(
										'button',
										{
											type: 'button',
											className: 'pad-btn pad-btn-sm',
											onClick: () => onOpen(item.id),
											disabled: busy
										},
										'Open'
									),
									h(
										'button',
										{
											type: 'button',
											className: 'pad-btn pad-btn-sm',
											onClick: () => onUseTemplate(item.id),
											disabled: busy
										},
										'Template'
									),
									h(
										'button',
										{
											type: 'button',
											className: 'pad-btn pad-btn-sm pad-btn-danger',
											onClick: () => onDelete(item.id, item.name),
											disabled: busy
										},
										'Delete'
									)
								)
							)
						)
			)
		)
	);
}
