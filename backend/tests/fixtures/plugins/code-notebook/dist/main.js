const BOOK =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>';

export function activate(ctx) {
  ctx.registerPanel({
    id: 'book',
    name: 'Notebook',
    icon: BOOK,
    sessions: ['code'],
    mount(container, { sessionId, itemId, onSelectItem }) {
      const heading = document.createElement('h2');
      heading.dataset.testid = 'notebook-heading';
      const show = (id) => {
        heading.textContent = id ? `Notebook: ${id}` : 'No notebook yet';
      };
      show(itemId);
      container.append(heading);
      const stop = onSelectItem(show);
      return () => {
        stop();
        heading.remove();
      };
    },
  });
  ctx.onNotification('notebook', ({ sessionId, title }) => {
    ctx.announceItem({
      panelId: 'book',
      sessionId,
      itemId: title,
      label: `New notebook: ${title}`,
    });
  });
}
