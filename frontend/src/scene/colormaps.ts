// Okabe-Ito meanings, fixed across the app (plan section 8):
//   green good/covered, vermilion problem/tight/missing, orange caution, sky -> blue loose,
//   violet interactive only (never data).
export const OKABE = {
  green: "#009E73",
  vermilion: "#D55E00",
  orange: "#E69F00",
  sky: "#56B4E9",
  blue: "#0072B2",
  violet: "#A78BFA",
} as const;

export type HeatKind = "gap" | "dist" | "clearance" | "pressure" | "coverage" | "estimated";

export interface ColorStop {
  v: number;
  color: string;
}

/** Stops per scale, in the attribute's units (mm unless noted). Shared by the shader and the legend. */
export const SCALES: Record<HeatKind, { stops: ColorStop[]; unit: string; label: string; contours: boolean }> = {
  gap: {
    label: "Splint-to-skin gap",
    unit: "mm",
    contours: true,
    stops: [
      { v: 0.0, color: OKABE.vermilion },
      { v: 0.5, color: OKABE.orange },
      { v: 1.0, color: OKABE.green },
      { v: 2.0, color: OKABE.sky },
      { v: 3.5, color: OKABE.blue },
    ],
  },
  dist: {
    label: "Change since scan A",
    unit: "mm",
    contours: false, // values sit near a whole number (uniform swelling): lines would speckle
    stops: [
      { v: -3, color: OKABE.blue },
      { v: -1, color: OKABE.sky },
      { v: 0, color: "#9AA3AE" },
      { v: 1.5, color: OKABE.orange },
      { v: 3.5, color: OKABE.vermilion },
    ],
  },
  clearance: {
    label: "Old splint clearance",
    unit: "mm",
    contours: true,
    stops: [
      { v: -2, color: OKABE.vermilion },
      { v: -0.25, color: OKABE.vermilion },
      { v: 0.25, color: OKABE.orange },
      { v: 1.0, color: OKABE.green },
      { v: 3.0, color: OKABE.sky },
    ],
  },
  pressure: {
    label: "Pressure (proxy)",
    unit: "",
    contours: false,
    stops: [
      { v: 0, color: OKABE.green },
      { v: 0.5, color: OKABE.orange },
      { v: 1, color: OKABE.vermilion },
    ],
  },
  estimated: {
    label: "Scanned / estimated",
    unit: "",
    contours: false,
    stops: [
      { v: 0, color: "#A3ABB6" },
      { v: 1, color: OKABE.sky },
    ],
  },
  coverage: {
    label: "Scan coverage",
    unit: "",
    contours: false,
    stops: [
      { v: 0, color: OKABE.vermilion },
      { v: 1, color: OKABE.green },
    ],
  },
};

export function hexToRgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

/** Piecewise-linear colour lookup (same maths as the shader). */
export function sample(kind: HeatKind, v: number): [number, number, number] {
  const st = SCALES[kind].stops;
  if (v <= st[0].v) return hexToRgb(st[0].color);
  for (let i = 1; i < st.length; i++) {
    if (v <= st[i].v) {
      const t = (v - st[i - 1].v) / (st[i].v - st[i - 1].v);
      const a = hexToRgb(st[i - 1].color);
      const b = hexToRgb(st[i].color);
      return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
    }
  }
  return hexToRgb(st[st.length - 1].color);
}

/** 256x1 RGBA lookup texture data spanning [min, max] of the scale. */
export function lutData(kind: HeatKind, n = 256): { data: Uint8Array; min: number; max: number } {
  const st = SCALES[kind].stops;
  const min = st[0].v;
  const max = st[st.length - 1].v;
  const data = new Uint8Array(n * 4);
  for (let i = 0; i < n; i++) {
    const c = sample(kind, min + ((max - min) * i) / (n - 1));
    data[i * 4] = Math.round(c[0] * 255);
    data[i * 4 + 1] = Math.round(c[1] * 255);
    data[i * 4 + 2] = Math.round(c[2] * 255);
    data[i * 4 + 3] = 255;
  }
  return { data, min, max };
}
