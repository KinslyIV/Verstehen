/** The left padding of a sidebar row `depth` folders deep. */
export const sidebarIndent = (depth: number) => `${0.5 + depth * 0.875}rem`;

/** The left padding of a session row `depth` folders deep. */
export const sessionIndent = (depth: number) => `${0.75 + depth * 0.875}rem`;

/** Where the nesting guide of folder level `level` runs: under that folder's chevron. */
export const guideOffset = (level: number) => `${0.5 + level * 0.875 + 0.4375}rem`;
