// Design tokens for non-CSS consumers (three.js materials/lights, Monaco theme, canvas drawing).
// Values mirror the --mo-* custom properties in src/app/globals.css; tokens.test.ts enforces parity.
// Source: docs/DESIGN.md (accent replaced by MockOS signal cyan, see docs/OPEN_QUESTIONS.md).

export const palette = {
  canvas: "#010102",
  "surface-1": "#0f1011",
  "surface-2": "#141516",
  "surface-3": "#18191a",
  "surface-4": "#191a1b",
  hairline: "#23252a",
  "hairline-strong": "#34343a",
  "hairline-tertiary": "#3e3e44",
  ink: "#f7f8f8",
  "ink-muted": "#d0d6e0",
  "ink-subtle": "#8a8f98",
  "ink-tertiary": "#62666d",
  primary: "#3bb4f2",
  "primary-hover": "#6ccaf7",
  "primary-focus": "#2a9fdc",
  "on-primary": "#021521",
  "inverse-canvas": "#ffffff",
  "inverse-ink": "#000000",
  success: "#27a644",
  warning: "#d6a21e",
  danger: "#e5484d",
  overlay: "#000000",
  "agent-technical": "#3bb4f2",
  "agent-hr": "#b59cf0",
  "agent-stress": "#f0904a",
  "agent-evaluator": "#8a8f98",
  "agent-candidate": "#f7f8f8",
} as const;

export type PaletteToken = keyof typeof palette;

/** CSS reference to a token, for inline styles / SVG attributes (e.g. Recharts). */
export const cssVar = (token: PaletteToken): string => `var(--mo-${token})`;

/** Chart series colours, derived from the tokens (matches --chart-1..5 in globals.css). */
export const chartColors = [
  cssVar("primary"),
  cssVar("ink-muted"),
  cssVar("agent-hr"),
  cssVar("agent-stress"),
  cssVar("success"),
] as const;

export const radii = { xs: 4, sm: 6, md: 8, lg: 12, xl: 16, xxl: 24, pill: 9999 } as const;
export const spacing = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  lg: 24,
  xl: 32,
  xxl: 48,
  section: 96,
} as const;
