import { useStore } from "../state/store";
import { BigStat, Key, Legend } from "../ui/common";

export function FitStep() {
  const scan = useStore((s) => (s.scanA ? s.scans[s.scanA] : null));
  const heat = useStore((s) => s.heatmap);
  const comfort = useStore((s) => s.comfort);
  return (
    <>
      <h2>Fit</h2>
      <BigStat value={scan?.wristCircMm != null ? (scan.wristCircMm / 10).toFixed(1) : null} unit="cm" label="wrist circumference" />
      {heat ? <Legend kind={comfort ? "pressure" : "gap"} /> : <div className="hint">Heatmap off</div>}
      <p className="hint">
        Hover the splint to read the gap. <Key k="F" /> heatmap · <Key k="P" /> comfort · <Key k="M" /> tape compare
      </p>
    </>
  );
}
