import { useEffect, useState } from "react";

import { session } from "../app/session";
import { useStore } from "../state/store";
import { Bar, Key, Ring } from "../ui/common";

const PARTS = [
  { id: "top", label: "Top" },
  { id: "bottom", label: "Bottom" },
  { id: "total", label: "Total" },
] as const;

interface Underside {
  estimated_pct: number;
  estimated_area_cm2: number;
  scanned: boolean;
}

/** Top / bottom / whole arm, with how much of the underside the phone actually saw. */
function ArmParts({ scanId }: { scanId: string }) {
  const part = useStore((s) => s.scanPart);
  const [info, setInfo] = useState<Underside | null>(null);
  useEffect(() => {
    let live = true;
    fetch(session.url(`/api/scans/${scanId}/underside`) ?? "")
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => live && setInfo(j))
      .catch(() => live && setInfo(null));
    return () => {
      live = false;
    };
  }, [scanId]);
  return (
    <div className="card" style={{ display: "grid", gap: "0.6em" }}>
      <div className="label">Arm view</div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "0.35em" }} role="group" aria-label="arm view">
        {PARTS.map((p) => (
          <button
            key={p.id}
            className={`tab ${part === p.id ? "on" : ""}`}
            aria-pressed={part === p.id}
            onClick={() => useStore.setState({ scanPart: p.id })}
          >
            {p.label}
          </button>
        ))}
      </div>
      <div style={{ display: "flex", gap: "1.2em", flexWrap: "wrap" }} className="hint">
        <span>
          <i className="swatch" style={{ background: "#A3ABB6" }} /> Scanned
        </span>
        <span>
          <i className="swatch" style={{ background: "var(--sky)" }} /> Estimated (hidden from the phone)
        </span>
      </div>
      {info && (
        <dl className="kv">
          <dt>Underside</dt>
          <dd>{info.scanned ? "scanned" : `${Math.round(info.estimated_pct)} % estimated`}</dd>
        </dl>
      )}
    </div>
  );
}

interface QualityCheck {
  id: string;
  label: string;
  ok: boolean;
  value: string;
  tip: string;
}

/** After a scan: what was good, what to redo, and how. */
function ScanQuality({ scanId }: { scanId: string }) {
  const [checks, setChecks] = useState<QualityCheck[] | null>(null);
  useEffect(() => {
    let live = true;
    fetch(session.url(`/api/scans/${scanId}/quality`) ?? "")
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => live && setChecks(j?.checks ?? null))
      .catch(() => live && setChecks(null));
    return () => {
      live = false;
    };
  }, [scanId]);
  if (!checks) return null;
  const bad = checks.filter((c) => !c.ok);
  return (
    <div className="card">
      <div className="label">Scan quality · {bad.length ? `${bad.length} to improve` : "good"}</div>
      <ul className="checks quality">
        {checks.map((c) => (
          <li key={c.id} className={c.ok ? "" : "warn"}>
            <span>
              {c.label} <span className="hint">{c.value}</span>
              {!c.ok && <span className="tip">{c.tip}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ScanStep() {
  const scan = useStore((s) => (s.scanA ? s.scans[s.scanA] : null));
  const scanId = useStore((s) => s.scanA);
  const transport = useStore((s) => s.transport);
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
      {scan?.state === "ready" && scan.skinUrl && scanId && transport === "ws" && <ScanQuality scanId={scanId} />}
      {scan?.state === "ready" && scan.skinUrl && scanId && transport === "ws" && <ArmParts scanId={scanId} />}
      <div className="card" style={{ display: "grid", gap: "0.6em" }}>
        <div className="label">Coverage by region</div>
        <Bar label="Thumb" pct={cov?.regions.thumb ?? 0} />
        <Bar label="Wrist" pct={cov?.regions.wrist ?? 0} />
        <Bar label="Forearm" pct={cov?.regions.forearm ?? 0} />
      </div>
      <button className="action" onClick={() => session.mainAction("scan")}>
        {streaming ? "Stop" : scan?.state === "ready" ? "Scan again" : "Scan"} <Key k="Space" />
      </button>
    </>
  );
}
