import { useEffect, useRef } from "react";

import { keyEvents } from "../app/keyboard";
import { useStore } from "../state/store";
import { BigStat, Key, Legend } from "../ui/common";

export function FitStep() {
  const scan = useStore((s) => (s.scanA ? s.scans[s.scanA] : null));
  const heat = useStore((s) => s.heatmap);
  const comfort = useStore((s) => s.comfort);
  const tape = useStore((s) => s.tapeCm);
  const input = useRef<HTMLInputElement>(null);

  // M: tape compare, type the tape-measure reading
  useEffect(() => {
    const on = () => input.current?.focus();
    keyEvents.addEventListener("tape", on);
    return () => keyEvents.removeEventListener("tape", on);
  }, []);

  const scanCm = scan?.wristCircMm != null ? scan.wristCircMm / 10 : null;
  const diff = tape != null && scanCm != null ? scanCm - tape : null;
  return (
    <>
      <h2>Fit</h2>
      <BigStat value={scanCm != null ? scanCm.toFixed(1) : null} unit="cm" label="wrist circumference (scan)" />
      <label className="card" style={{ display: "grid", gap: "0.3em" }}>
        <span>
          Tape measure <Key k="M" />
        </span>
        <input
          ref={input}
          type="number"
          step="0.1"
          min="5"
          max="60"
          placeholder="cm"
          value={tape ?? ""}
          onChange={(e) => useStore.setState({ tapeCm: e.target.value === "" ? null : Number(e.target.value) })}
          onKeyDown={(e) => e.stopPropagation()}
          style={{ font: "inherit", padding: "0.2em 0.4em", background: "var(--bg)", color: "var(--text)", border: "1px solid var(--border)", borderRadius: 8 }}
        />
        {diff != null && (
          <span style={{ color: Math.abs(diff) <= 0.5 ? "var(--green)" : "var(--orange)" }}>
            scan {diff >= 0 ? "+" : "−"}
            {Math.abs(diff).toFixed(1)} cm vs tape
          </span>
        )}
      </label>
      {heat ? <Legend kind={comfort ? "pressure" : "gap"} /> : <div className="hint">Heatmap off</div>}
      <p className="hint">
        Hover the splint to read the gap. <Key k="F" /> heatmap · <Key k="P" /> comfort
      </p>
    </>
  );
}
