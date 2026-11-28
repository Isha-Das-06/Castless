// Design tokens shared by CSS (theme.css mirrors these) and canvas/SVG code.
export const TOKENS = {
  dark: { bg: "#0E1116", panel: "#171B22", border: "#2A313C", text: "#F4F1EA", muted: "#A3ABB6" },
  light: { bg: "#F4F1EA", panel: "#FFFFFF", border: "#D8D2C4", text: "#14171C", muted: "#5B6470" },
  splint: "#EDE8DF",
  arm: "#9AA0A8",
  okabe: {
    green: "#009E73",
    vermilion: "#D55E00",
    orange: "#E69F00",
    sky: "#56B4E9",
    blue: "#0072B2",
    violet: "#A78BFA",
  },
  font: '"Atkinson Hyperlegible Next", system-ui, sans-serif',
  fontSticker: '"Fredoka", "Atkinson Hyperlegible Next", system-ui, sans-serif',
} as const;
