import { session } from "../app/session";
import { useStore } from "../state/store";
import { BigStat, Key, Legend, Stats } from "../ui/common";
import { PhoneImport } from "../ui/PhoneImport";

const sign = (v: number, d = 0) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(d)}`;

/** Circumference along the forearm, scan A vs scan B (hand-written SVG). */
function CircProfile({ profile }: { profile: [number, number, number][] }) {
  if (profile.length < 2) return null;
  const W = 520;
  const H = 170;
  const zs = profile.map((p) => p[0]);
  const vals = profile.flatMap((p) => [p[1], p[2]]);
  const z0 = Math.min(...zs);
  const z1 = Math.max(...zs);
  const v0 = Math.min(...vals) - 4;
  const v1 = Math.max(...vals) + 4;
  const x = (z: number) => 40 + ((z - z0) / (z1 - z0)) * (W - 60);
  const y = (v: number) => H - 26 - ((v - v0) / (v1 - v0)) * (H - 40);
  const path = (i: 1 | 2) => profile.map((p, k) => `${k ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[i]).toFixed(1)}`).join("");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="circumference along the forearm, before and after">
      <path d={path(1)} fill="none" stroke="var(--muted)" strokeWidth={2} strokeDasharray="6 5" />
      <path d={path(2)} fill="none" stroke="var(--vermilion)" strokeWidth={2.5} />
      <text x={40} y={H - 4} fill="var(--muted)" fontSize={20}>
        wrist
      </text>
      <text x={W - 20} y={H - 4} fill="var(--muted)" fontSize={20} textAnchor="end">
        elbow
      </text>
      <text x={W - 20} y={22} fill="var(--vermilion)" fontSize={20} textAnchor="end">
        now
      </text>
      <text x={W - 20} y={46} fill="var(--muted)" fontSize={20} textAnchor="end">
        before
      </text>
    </svg>
  );
}

export function RescanStep() {
  const c = useStore((s) => s.compare);
  const view = useStore((s) => s.rescanView);
  const scanB = useStore((s) => (s.scanB ? s.scans[s.scanB] : null));
  const rescanRecording = useStore((s) => s.rescanRecording);
  const transport = useStore((s) => s.transport);
  if (!c) {
    const busy = scanB && scanB.state !== "ready" && scanB.state !== "error";
    return (
      <>
        <h2>Rescan</h2>
        <p className="lede">Days later, the arm is scanned again. The old splint is checked against the new arm.</p>
        {transport === "ws" && (
          <div className="card">
            <dl className="kv">
              <dt>Rescan recording</dt>
              <dd style={{ color: rescanRecording ? "var(--green)" : "var(--orange)" }}>
                {rescanRecording ? "ready" : "not sent yet"}
              </dd>
            </dl>
          </div>
        )}
        {transport === "ws" && !rescanRecording && <PhoneImport label="B" />}
        <button className="action" onClick={() => session.mainAction("rescan")} disabled={!!busy || (transport === "ws" && !rescanRecording)}>
          {busy ? `Scanning… ${scanB?.coverage ? Math.round(scanB.coverage.pct) + "%" : ""}` : "Rescan"} <Key k="Space" />
        </button>
        {scanB?.state === "ready" && (
          <div className="hint" role="status">
            <span className="spinner" aria-hidden /> Comparing with your first scan…
          </div>
        )}
      </>
    );
  }
  return (
    <>
      <h2>Rescan</h2>
      <Stats>
        <BigStat value={sign(c.delta_ml)} unit="mL" label="Forearm volume change (20–120 mm)" color="var(--vermilion)" />
      </Stats>
      <Stats>
        <BigStat size="mid" value={sign(c.median_radial_mm, 1)} unit="mm" label="Median radial" />
        <BigStat size="mid" value={`${Math.round(c.interference_pct ?? 0)}`} unit="%" label="Old splint too tight" />
      </Stats>
      <div className="card">
        <div className="label">Circumference, wrist to elbow</div>
        <CircProfile profile={(c.circ_profile ?? []) as [number, number, number][]} />
      </div>
      {view === "old" ? <Legend kind="clearance" /> : <Legend kind="dist" />}
      {c.align_warning && <div className="hint">Alignment uncertain: landmark-only fit.</div>}
      <button className="action secondary" onClick={() => session.mainAction("rescan")}>
        {view === "old" ? "Show the regenerated splint" : "Show the old splint"} <Key k="Space" />
      </button>
      <button className="action secondary" onClick={() => session.send({ type: "rescan.start" })}
        disabled={transport === "ws" && !rescanRecording}>
        Rescan again
      </button>
    </>
  );
}
