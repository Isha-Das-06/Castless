// Panels for steps whose backend arrives in later slices. Each shows what it can from the store.
import { useStore } from "../state/store";
import { BigStat } from "../ui/common";

export function DesignStep() {
  return (
    <>
      <h2>Design</h2>
      <p className="lede">Patterns, name and stickers arrive with the design layer.</p>
    </>
  );
}

export function RescanStep() {
  const c = useStore((s) => s.compare);
  return (
    <>
      <h2>Rescan</h2>
      {c ? (
        <>
          <BigStat value={`${c.delta_ml >= 0 ? "+" : ""}${c.delta_ml.toFixed(0)}`} unit="mL" label="volume change" />
          <BigStat size="mid" value={`${c.median_radial_mm >= 0 ? "+" : ""}${c.median_radial_mm.toFixed(1)}`} unit="mm" label="median radial" />
        </>
      ) : (
        <p className="lede">Press Space to rescan the arm.</p>
      )}
    </>
  );
}

export function TimelineStep() {
  return <h2>Timeline</h2>;
}
export function ArStep() {
  return <h2>AR</h2>;
}
export function OutputsStep() {
  return <h2>Outputs</h2>;
}
