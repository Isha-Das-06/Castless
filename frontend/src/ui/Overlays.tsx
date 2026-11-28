import { useEffect, useState } from "react";

import { session } from "../app/session";
import { useStore } from "../state/store";

export function Toasts() {
  const toasts = useStore((s) => s.toasts);
  const dismiss = useStore((s) => s.dismissToast);
  useEffect(() => {
    if (!toasts.length) return;
    const t = setTimeout(() => dismiss(toasts[0].id), 6000);
    return () => clearTimeout(t);
  }, [toasts, dismiss]);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className="toast" onClick={() => dismiss(t.id)}>
          <span className="code">{t.code}</span>
          {t.message}
          {t.hint ? <div className="hint">{t.hint}</div> : null}
        </div>
      ))}
    </div>
  );
}

export function Progress() {
  const p = useStore((s) => s.progress);
  if (!p) return null;
  return (
    <div className="progress card">
      <div className="hint">{p.label}</div>
      <div className="bar">
        <i style={{ width: `${p.pct}%`, background: "var(--violet)" }} />
      </div>
    </div>
  );
}

export function DebugOverlay({ fps }: { fps: () => number }) {
  const on = useStore((s) => s.debug);
  const s = useStore();
  const [, tick] = useState(0);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(t);
  }, [on]);
  if (!on) return null;
  return (
    <div className="debug">
      {[
        `fps ${fps().toFixed(0)}  conn ${s.conn}  transport ${s.transport}  mode ${s.mode}`,
        `sid ${s.sid}  msgs ${s.msgCount}`,
        `scanA ${s.scanA ?? "-"}  scanB ${s.scanB ?? "-"}`,
        `req latest ${session.scheduler.latest} sent ${session.scheduler.lastSent} inflight ${session.scheduler.inflight ?? "-"}`,
        `design ${s.design?.req_id ?? "-"} ${s.design?.quality ?? ""} final ${s.finalDesign?.design_id ?? "-"}`,
        "axes: +x = y×z  +y dorsal (up)  +z proximal",
      ].join("\n")}
    </div>
  );
}
