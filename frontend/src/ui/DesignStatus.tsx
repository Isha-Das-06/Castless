import { useEffect, useState } from "react";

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
