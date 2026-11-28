import type { ReactNode } from "react";

import { SCALES, type HeatKind } from "../scene/colormaps";

export function BigStat(props: { value: string | number | null; unit?: string; label?: string; size?: "big" | "mid"; color?: string }) {
  return (
    <div className={`bigstat ${props.size === "mid" ? "mid" : ""}`}>
      <div>
        <span className="v" style={props.color ? { color: props.color } : undefined}>
          {props.value ?? "–"}
        </span>
        {props.unit && <span className="u">{props.unit}</span>}
      </div>
      {props.label && <div className="l">{props.label}</div>}
    </div>
  );
}

export function Legend({ kind }: { kind: HeatKind }) {
  const sc = SCALES[kind];
  const min = sc.stops[0].v;
  const max = sc.stops[sc.stops.length - 1].v;
  const grad = sc.stops.map((s) => `${s.color} ${(((s.v - min) / (max - min)) * 100).toFixed(1)}%`).join(", ");
  return (
    <div className="legend card" aria-label={`${sc.label} legend`}>
      <div>
        {sc.label}
        {sc.unit ? ` (${sc.unit})` : ""}
        {sc.contours ? <span className="hint"> · lines every 1 mm</span> : null}
      </div>
      <div className="ramp" style={{ background: `linear-gradient(90deg, ${grad})` }} />
      <div className="ticks">
        {sc.stops.map((s) => (
          <span key={s.v}>{s.v}</span>
        ))}
      </div>
    </div>
  );
}

export function Bar({ label, pct }: { label: string; pct: number }) {
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <span>{label}</span>
        <span className="hint">{Math.round(pct)}%</span>
      </div>
      <div className={`bar ${pct < 70 ? "low" : ""}`}>
        <i style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
    </div>
  );
}

export function Ring({ pct, size = 180 }: { pct: number; size?: number }) {
  const r = size / 2 - 12;
  const c = 2 * Math.PI * r;
  const good = pct >= 85;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`coverage ${Math.round(pct)} percent`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--border)" strokeWidth={14} />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke={good ? "var(--green)" : "var(--vermilion)"}
        strokeWidth={14}
        strokeLinecap="round"
        strokeDasharray={`${(c * Math.min(pct, 100)) / 100} ${c}`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
        style={{ transition: "stroke-dasharray 0.4s" }}
      />
      <text x="50%" y="54%" textAnchor="middle" fontSize={size / 4.2} fontWeight={700} fill="var(--text)">
        {Math.round(pct)}%
      </text>
    </svg>
  );
}

export function Section({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <div className="card">
      {title && <div className="hint" style={{ marginBottom: "0.3em" }}>{title}</div>}
      {children}
    </div>
  );
}

export function Key({ k }: { k: string }) {
  return <span className="kbd">{k}</span>;
}
