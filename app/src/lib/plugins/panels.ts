/** A plugin's panel as a side-panel tab value; core tabs have no colon, so none can clash. */
export const panelTab = (pluginId: string, panelId: string) => `plugin:${pluginId}:${panelId}`;

/** Every tab value of one plugin starts with this. */
export const panelTabPrefix = (pluginId: string) => `plugin:${pluginId}:`;
