import { engineRef } from "../app/Viewport";
import type { TimelinePoint } from "../net/protocol";
import { useStore } from "../state/store";
import { BigStat, Stats } from "../ui/common";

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
      {[0.25, 0.5, 0.75].map((f) => (
        <line key={f} x1={P.l} x2={W - P.r} y1={P.t + f * (H - P.t - P.b)} y2={P.t + f * (H - P.t - P.b)} stroke="var(--border)" strokeWidth={1} />
      ))}
      <line x1={P.l} x2={W - P.r} y1={H - P.b} y2={H - P.b} stroke="var(--border-strong)" strokeWidth={1.5} />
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
        day {last}
      </text>
      {lastReal && (
        <line
          x1={x(trendFrom)}
          y1={y(trendV)}
          x2={x(last + 0.5)}
          y2={y(trendV + rate * (last + 0.5 - trendFrom))}
          stroke="var(--orange)"
          strokeWidth={2}
          strokeDasharray="8 6"
        />
      )}
      {sim.length > 0 && lastReal && (
        <path d={line([lastReal, ...sim])} fill="none" stroke="var(--muted)" strokeWidth={2} strokeDasharray="3 5" />
      )}
      <path d={line(real)} fill="none" stroke="var(--accent-text)" strokeWidth={2.5} />
      {real.map((q) => (
        <circle key={q.p.scan_id} cx={x(q.i)} cy={y(q.p.vol_ml)} r={6} fill="var(--accent-text)" />
      ))}
      {sim.map((q) => (
        <circle key={q.p.scan_id} cx={x(q.i)} cy={y(q.p.vol_ml)} r={6} fill="var(--raised)" stroke="var(--muted)" strokeWidth={2} />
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
      <div className="card">
        <div className="label">Forearm volume (mL)</div>
        <VolumeChart points={tl.points} rate={tl.trend.ml_per_day} />
        {anySim && <div className="hint">Hollow points are simulated, not measured.</div>}
      </div>
      <Stats>
        <BigStat
          size="mid"
          value={refit != null ? `~${Math.max(1, Math.round(refit))}` : "–"}
          unit="days"
          label={`Until refit (${Math.round(tl.trend.threshold_ml)} mL threshold)`}
        />
        <BigStat size="mid" value={tl.trend.ml_per_day.toFixed(1)} unit="mL/d" label="Trend" />
      </Stats>
      <label className="slider card">
        <span>Scan A → scan B</span>
        <span className="val">{Math.round(t * 100)}%</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={t}
          style={{ ["--pct" as string]: `${t * 100}%` }}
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
