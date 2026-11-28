// The six stickers (same shapes as castless/geometry/design2d.py shape_sdf), drawn big for the
// sticker-book Design step.
export const STICKERS = ["star", "heart", "circle", "bolt", "flower", "paw"] as const;
export type StickerDesign = (typeof STICKERS)[number];

const COLORS: Record<StickerDesign, string> = {
  star: "#E69F00",
  heart: "#D55E00",
  circle: "#56B4E9",
  bolt: "#F0E442",
  flower: "#CC79A7",
  paw: "#009E73",
};

export function StickerIcon({ design, size = 72 }: { design: StickerDesign; size?: number }) {
  const c = COLORS[design];
  const s = size;
  const common = { fill: c, stroke: "#14171C", strokeWidth: 3, strokeLinejoin: "round" as const };
  let shape;
  switch (design) {
    case "star": {
      const pts = Array.from({ length: 10 }, (_, i) => {
        const r = i % 2 ? 0.22 : 0.48;
        const a = -Math.PI / 2 + (i * Math.PI) / 5;
        return `${0.5 + r * Math.cos(a)},${0.52 + r * Math.sin(a)}`;
      }).join(" ");
      shape = <polygon points={pts} transform={`scale(${s})`} {...common} strokeWidth={3 / s} />;
      break;
    }
    case "heart":
      shape = (
        <path
          d="M0.5 0.85 C0.15 0.6 0.05 0.42 0.12 0.26 C0.2 0.1 0.42 0.1 0.5 0.3 C0.58 0.1 0.8 0.1 0.88 0.26 C0.95 0.42 0.85 0.6 0.5 0.85 Z"
          transform={`scale(${s})`}
          {...common}
          strokeWidth={3 / s}
        />
      );
      break;
    case "circle":
      shape = <circle cx={s / 2} cy={s / 2} r={s * 0.4} {...common} />;
      break;
    case "bolt":
      shape = (
        <polygon
          points="0.58,0.05 0.2,0.55 0.46,0.55 0.38,0.95 0.8,0.4 0.53,0.4"
          transform={`scale(${s})`}
          {...common}
          strokeWidth={3 / s}
        />
      );
      break;
    case "flower":
      shape = (
        <g {...common}>
          {Array.from({ length: 6 }, (_, i) => {
            const a = (i * Math.PI) / 3;
            return <circle key={i} cx={s / 2 + Math.cos(a) * s * 0.22} cy={s / 2 + Math.sin(a) * s * 0.22} r={s * 0.17} />;
          })}
          <circle cx={s / 2} cy={s / 2} r={s * 0.14} fill="#F4F1EA" />
        </g>
      );
      break;
    case "paw":
      shape = (
        <g {...common}>
          <ellipse cx={s / 2} cy={s * 0.64} rx={s * 0.24} ry={s * 0.19} />
          {[-0.27, -0.09, 0.09, 0.27].map((dx, i) => (
            <circle key={i} cx={s / 2 + dx * s} cy={s * (i === 0 || i === 3 ? 0.36 : 0.26)} r={s * 0.09} />
          ))}
        </g>
      );
      break;
  }
  return (
    <svg width={s} height={s} viewBox={`0 0 ${s} ${s}`} aria-hidden>
      {shape}
    </svg>
  );
}
