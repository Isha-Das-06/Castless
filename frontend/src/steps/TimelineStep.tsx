import { engineRef } from "../app/Viewport";
import type { TimelinePoint } from "../net/protocol";
import { useStore } from "../state/store";
import { BigStat } from "../ui/common";

/** Hand-written SVG volume chart: real scans solid, simulated points hollow and dashed, trend dashed. */
function VolumeChart({ points, rate }: { points: TimelinePoint[]; rate: number }) {
  const W = 560;
  const H = 260;
  const P = { l: 64, r: 16, t: 16, b: 40 };
  const days = points.map((_, i) => i);
  const vols = points.map((p) => p.vol_ml);
  const v0 = Math.min(...vols) - 10;
  const v1 = Math.max(...vols) + 10;
  const x = (d: number) => P.l + (d / Math.max(days.length - 1, 1)) * (W - P.l - P.r);
  const y = (v: number) => P.t + (1 - (v - v0) / (v1 - v0)) * (H - P.t - P.b);
  const real = points.map((p, i) => ({ p, i })).filter((q) => !q.p.simulated);
  const sim = points.map((p, i) => ({ p, i })).filter((q) => q.p.simulated);
  const lastReal = real[real.length - 1];
  const line = (pts: { p: TimelinePoint; i: number }[]) =>
    pts.map((q, k) => `${k ? "L" : "M"}${x(q.i).toFixed(1)},${y(q.p.vol_ml).toFixed(1)}`).join("");
  const last = points.length - 1;
  const trendFrom = lastReal ? lastReal.i : 0;
  const trendV = lastReal ? lastReal.p.vol_ml : vols[0];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="forearm volume over time">
      <line x1={P.l} x2={W - P.r} y1={H - P.b} y2={H - P.b} stroke="var(--border)" strokeWidth={2} />
      <text x={P.l - 8} y={y(v1 - 10)} fill="var(--muted)" fontSize={20} textAnchor="end">
        {Math.round(v1 - 10)}
      </text>
      <text x={P.l - 8} y={y(v0 + 10)} fill="var(--muted)" fontSize={20} textAnchor="end">
        {Math.round(v0 + 10)}
      </text>
      <text x={P.l} y={H - 8} fill="var(--muted)" fontSize={20}>
        day 0
      </text>
      <text x={W - P.r} y={H - 8} fill="var(--muted)" fontSize={20} textAnchor="end">
        mL
      </text>
      {lastReal && (
        <line
          x1={x(trendFrom)}
          y1={y(trendV)}
          x2={x(last + 0.5)}
          y2={y(trendV + rate * (last + 0.5 - trendFrom))}
          stroke="var(--orange)"
          strokeWidth={3}
          strokeDasharray="10 8"
        />
      )}
      {sim.length > 0 && lastReal && (
        <path d={line([lastReal, ...sim])} fill="none" stroke="var(--muted)" strokeWidth={3} strokeDasharray="4 6" />
      )}
      <path d={line(real)} fill="none" stroke="var(--text)" strokeWidth={4} />
      {real.map((q) => (
        <circle key={q.p.scan_id} cx={x(q.i)} cy={y(q.p.vol_ml)} r={9} fill="var(--text)" />
      ))}
      {sim.map((q) => (
        <circle key={q.p.scan_id} cx={x(q.i)} cy={y(q.p.vol_ml)} r={8} fill="var(--panel)" stroke="var(--muted)" strokeWidth={3} />
      ))}
    </svg>
  );
}

export function TimelineStep() {
  const tl = useStore((s) => s.timeline);
  const t = useStore((s) => s.morphT);
  if (!tl) {
    return (
      <>
        <h2>Timeline</h2>
        <p className="lede">Rescan to start a volume history.</p>
      </>
    );
  }
  const refit = tl.trend.refit_in_days;
  const anySim = tl.points.some((p) => p.simulated);
  return (
    <>
      <h2>Timeline</h2>
      <VolumeChart points={tl.points} rate={tl.trend.ml_per_day} />
      {anySim && <div className="hint">Hollow points are simulated (not measured).</div>}
      <BigStat
        size="mid"
        value={refit != null ? `~${Math.max(1, Math.round(refit))}` : "–"}
        unit="days"
        label={`refit when volume moves ${Math.round(tl.trend.threshold_ml)} mL (${tl.trend.ml_per_day.toFixed(1)} mL/day)`}
      />
      <label className="slider">
        <span>Scan A → scan B</span>
        <span className="val">{Math.round(t * 100)}%</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={t}
          onChange={(e) => {
            const v = Number(e.target.value);
            useStore.setState({ morphT: v });
            engineRef?.timeline.set(v);
          }}
        />
      </label>
    </>
  );
}
