import { TOOL_NAMES } from './assets/contract.js';
import { toolRenderer } from './assets/ui-card.js';
import { renderSettings } from './assets/ui-settings.js';
import { PluginStore } from './assets/ui-state.js';
import { dropParked } from './assets/ui-keepalive.js';
import { registerCodePanel } from './assets/ui-code.js';
import { registerLessonPanel, watchSavedNotebooks } from './assets/ui-lesson.js';

export function activate(ctx) {
  const store = new PluginStore(ctx);
  ctx.signal.addEventListener('abort', dropParked, {once: true});
  for (const name of [TOOL_NAMES.visualize, TOOL_NAMES.update]) {
    ctx.registerToolRenderer(toolRenderer(name, store, ctx.app.openSettings));
  }
  registerCodePanel(ctx, store);
  registerLessonPanel(ctx);
  watchSavedNotebooks(ctx, store, ctx.app.openSettings);
  ctx.registerSettings({
    mount: (container, signal) => renderSettings(container, signal, store, ctx.ui)
  });
}
