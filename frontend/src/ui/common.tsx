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
      <div style={{ display: "flex", justifyContent: "space-between", gap: "1em" }}>
        <span>
          {sc.label}
          {sc.unit ? <span className="hint"> ({sc.unit})</span> : null}
        </span>
        {sc.contours ? <span className="hint">1 mm contours</span> : null}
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
    <div className="region">
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <span>{label}</span>
        <span className="pct">{Math.round(pct)}%</span>
      </div>
      <div className={`bar ${pct < 70 ? "low" : ""}`}>
        <i style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
    </div>
  );
}

export function Ring({ pct, size = 140 }: { pct: number; size?: number }) {
  const r = size / 2 - 8;
  const c = 2 * Math.PI * r;
  const good = pct >= 85;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`coverage ${Math.round(pct)} percent`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--border)" strokeWidth={6} />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke={good ? "var(--green)" : "var(--vermilion)"}
        strokeWidth={6}
        strokeLinecap="round"
        strokeDasharray={`${(c * Math.min(pct, 100)) / 100} ${c}`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
        style={{ transition: "stroke-dasharray 0.4s" }}
      />
      <text x="50%" y="50%" dy="0.35em" textAnchor="middle" fontSize={size / 4.6} fontWeight={500} fill="var(--text)" style={{ fontFamily: "var(--mono)" }}>
        {Math.round(pct)}%
      </text>
    </svg>
  );
}

export function Section({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <div className="card">
      {title && <div className="label" style={{ marginBottom: "0.4em" }}>{title}</div>}
      {children}
    </div>
  );
}

export function Key({ k }: { k: string }) {
  return <span className="kbd">{k}</span>;
}

/** A row of readouts sharing one bordered strip. */
export function Stats({ children }: { children: ReactNode }) {
  return <div className="stats">{children}</div>;
}
