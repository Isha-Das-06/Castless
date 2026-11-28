import { session } from "../app/session";
import { useStore } from "../state/store";
import { Bar, Key, Ring } from "../ui/common";

export function ScanStep() {
  const scan = useStore((s) => (s.scanA ? s.scans[s.scanA] : null));
  const cov = scan?.coverage;
  const streaming = scan?.state === "streaming";
  const prompt =
    scan?.state === "processing" || scan?.state === "fusing"
      ? "Building the arm…"
      : scan?.state === "ready"
        ? "Scan complete"
        : (cov?.prompt ?? (streaming ? "Keep sweeping slowly" : "Press Space to scan"));
  return (
    <>
      <h2>Scan</h2>
      <div className="card" style={{ display: "flex", alignItems: "center", gap: "1.1em" }}>
        <Ring pct={cov?.pct ?? 0} />
        <dl className="kv" style={{ flex: 1 }}>
          <dt>Frames</dt>
          <dd>{scan ? scan.frames : "–"}</dd>
          <dt>Rate</dt>
          <dd>{scan && streaming ? `${scan.fps.toFixed(0)} fps` : "–"}</dd>
          <dt>Tracking</dt>
          <dd>{scan?.tracking ?? "–"}</dd>
        </dl>
      </div>
      <div className="prompt" aria-live="polite">
        {prompt}
      </div>
      <div className="card" style={{ display: "grid", gap: "0.6em" }}>
        <div className="label">Coverage by region</div>
        <Bar label="Thumb" pct={cov?.regions.thumb ?? 0} />
        <Bar label="Wrist" pct={cov?.regions.wrist ?? 0} />
        <Bar label="Forearm" pct={cov?.regions.forearm ?? 0} />
      </div>
      <button className="action" onClick={() => session.mainAction("scan")}>
        {streaming ? "Stop" : "Scan"} <Key k="Space" />
      </button>
    </>
  );
}
