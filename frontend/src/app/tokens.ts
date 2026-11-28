// Design tokens shared by CSS (theme.css mirrors these) and canvas/SVG code.
export const TOKENS = {
  dark: { bg: "#0A0C0F", panel: "#13161B", border: "#252A32", text: "#E6E8EB", muted: "#8A929D" },
  light: { bg: "#E9ECF0", panel: "#FFFFFF", border: "#DDE1E6", text: "#14171C", muted: "#5B6470" },
  splint: "#EDE8DF",
  arm: "#9AA0A8",
  okabe: {
    green: "#009E73",
    vermilion: "#D55E00",
    orange: "#E69F00",
    sky: "#56B4E9",
    blue: "#0072B2",
    violet: "#2F74E0", // UI accent (name kept for older call sites)
  },
  font: '"IBM Plex Sans", system-ui, sans-serif',
  mono: '"IBM Plex Mono", ui-monospace, monospace',
  fontSticker: '"IBM Plex Sans", system-ui, sans-serif',
} as const;
