// The six stickers (same shapes as castless/geometry/design2d.py shape_sdf), drawn big for the
// sticker-book Design step.
export const STICKERS = ["star", "heart", "circle", "bolt", "flower", "paw"] as const;
export type StickerDesign = (typeof STICKERS)[number];

export const STICKER_COLORS: Record<StickerDesign, string> = {
  star: "#E69F00",
  heart: "#D55E00",
  circle: "#56B4E9",
  bolt: "#F0E442",
  flower: "#CC79A7",
  paw: "#009E73",
};

export function StickerIcon({ design, size = 72 }: { design: StickerDesign; size?: number }) {
  const c = STICKER_COLORS[design];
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

/** The same sticker drawn on a canvas (for the colored decals on the 3D splint). */
export function drawSticker(ctx: CanvasRenderingContext2D, design: string, s: number): void {
  const d = (STICKERS as readonly string[]).includes(design) ? (design as StickerDesign) : "star";
  ctx.clearRect(0, 0, s, s);
  ctx.fillStyle = STICKER_COLORS[d];
  ctx.strokeStyle = "#14171C";
  ctx.lineWidth = s * 0.045;
  ctx.lineJoin = "round";
  const path = new Path2D();
  const circle = (x: number, y: number, r: number) => {
    path.moveTo(x + r, y);
    path.arc(x, y, r, 0, Math.PI * 2);
  };
  switch (d) {
    case "star":
      for (let i = 0; i < 10; i++) {
        const r = i % 2 ? 0.22 : 0.48;
        const a = -Math.PI / 2 + (i * Math.PI) / 5;
        const x = (0.5 + r * Math.cos(a)) * s;
        const y = (0.52 + r * Math.sin(a)) * s;
        if (i) path.lineTo(x, y);
        else path.moveTo(x, y);
      }
      path.closePath();
      break;
    case "heart":
      path.moveTo(0.5 * s, 0.85 * s);
      path.bezierCurveTo(0.15 * s, 0.6 * s, 0.05 * s, 0.42 * s, 0.12 * s, 0.26 * s);
      path.bezierCurveTo(0.2 * s, 0.1 * s, 0.42 * s, 0.1 * s, 0.5 * s, 0.3 * s);
      path.bezierCurveTo(0.58 * s, 0.1 * s, 0.8 * s, 0.1 * s, 0.88 * s, 0.26 * s);
      path.bezierCurveTo(0.95 * s, 0.42 * s, 0.85 * s, 0.6 * s, 0.5 * s, 0.85 * s);
      path.closePath();
      break;
    case "circle":
      circle(s / 2, s / 2, s * 0.4);
      break;
    case "bolt": {
      const pts = [0.58, 0.05, 0.2, 0.55, 0.46, 0.55, 0.38, 0.95, 0.8, 0.4, 0.53, 0.4];
      for (let i = 0; i < pts.length; i += 2) (i ? path.lineTo : path.moveTo).call(path, pts[i] * s, pts[i + 1] * s);
      path.closePath();
      break;
    }
    case "flower":
      for (let i = 0; i < 6; i++) {
        const a = (i * Math.PI) / 3;
        circle(s / 2 + Math.cos(a) * s * 0.22, s / 2 + Math.sin(a) * s * 0.22, s * 0.17);
      }
      break;
    case "paw":
      path.ellipse(s / 2, s * 0.64, s * 0.24, s * 0.19, 0, 0, Math.PI * 2);
      [-0.27, -0.09, 0.09, 0.27].forEach((dx, i) => circle(s / 2 + dx * s, s * (i === 0 || i === 3 ? 0.36 : 0.26), s * 0.09));
      break;
  }
  ctx.stroke(path);
  ctx.fill(path);
  if (d === "flower") {
    ctx.fillStyle = "#F4F1EA";
    ctx.beginPath();
    ctx.arc(s / 2, s / 2, s * 0.14, 0, Math.PI * 2);
    ctx.fill();
  }
}
