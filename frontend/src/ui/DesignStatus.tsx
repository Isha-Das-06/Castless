import { useEffect, useRef, useState } from "react";

import { session } from "../app/session";
import { useStore } from "../state/store";

const JUST_UPDATED_MS = 2500;

/** Where the splint stands after a slider move: updating, building print-quality, just updated or up to date. */
export function useDesignStatus() {
  const busy = useStore((s) => s.designBusy);
  const updatedAt = useStore((s) => s.designUpdatedAt);
  const quality = useStore((s) => s.design?.quality);
  const [, tick] = useState(0);
  const fresh = updatedAt > 0 && Date.now() - updatedAt < JUST_UPDATED_MS;
  useEffect(() => {
    if (!fresh) return;
    const t = setTimeout(() => tick((n) => n + 1), JUST_UPDATED_MS - (Date.now() - updatedAt) + 20);
    return () => clearTimeout(t);
  }, [fresh, updatedAt]);
  if (busy === "draft") return { kind: "busy" as const, text: "Updating preview…" };
  if (busy === "final") return { kind: "busy" as const, text: "Building the print-quality splint (10–30 s)…" };
  if (fresh) return { kind: "fresh" as const, text: quality === "final" ? "Print-quality splint ready" : "Splint updated" };
  return { kind: "idle" as const, text: quality === "final" ? "Up to date · print-quality" : "Up to date · preview" };
}

/** Badge for the Parameters box. */
export function DesignStatus() {
  const st = useDesignStatus();
  return (
    <span className={`status ${st.kind}`} role="status" aria-live="polite">
      {st.kind === "busy" ? <i className="spinner" aria-hidden /> : <i className="tick" aria-hidden>✓</i>}
      {st.text}
    </span>
  );
}

/**
 * AR and Outputs need the print-quality splint. Opening them starts that build if it is missing
 * (once per visit) and shows its progress, instead of asking for a click.
 */
export function FinalSplintPending({ what }: { what: string }) {
  const final = useStore((s) => s.finalDesign);
  const design = useStore((s) => s.design);
  const busy = useStore((s) => s.designBusy);
  const asked = useRef(false);
  useEffect(() => {
    if (!final?.design_id && design && busy === "idle" && !asked.current) {
      asked.current = true;
      session.sliderRelease();
    }
  }, [final?.design_id, design, busy]);
  return (
    <div className="card" style={{ display: "grid", gap: "0.6em" }}>
      <div className="label">Print-quality splint</div>
      {busy !== "idle" || asked.current ? (
        <span className="status busy">
          <i className="spinner" aria-hidden />
          Building the print-quality splint for {what} (10–30 s)…
        </span>
      ) : !design ? (
        <span className="hint">Waiting for the first splint: scan first.</span>
      ) : (
        <button className="action" onClick={() => session.sliderRelease()}>
          Make the final splint
        </button>
      )}
    </div>
  );
}

/** Label over the 3D view while the splint is being rebuilt. */
export function DesignBusyOverlay() {
  const st = useDesignStatus();
  if (st.kind === "idle") return null;
  return (
    <div className={`busy-pill ${st.kind}`} aria-hidden>
      {st.kind === "busy" ? <i className="spinner" /> : <i className="tick">✓</i>}
      {st.text}
    </div>
  );
}
