import { useStore } from "../state/store";
import { BigStat, Stats } from "../ui/common";
import { SliderPanel } from "../ui/SliderPanel";

const CHECK_LABELS: Record<string, string> = {
  watertight: "Watertight",
  manifold: "Manifold",
  one_part: "One part",
  min_wall_mm: "Wall thickness",
  thin_area_pct: "No thin areas",
};

export function SplintStep() {
  const design = useStore((s) => s.design);
  const v = design?.validation;
  return (
    <>
      <h2>Splint</h2>
      <p className="lede">Dorsal 200° shell, 1 mm off the skin, trimmed at the knuckles with a thumb cut-out.</p>
      <SliderPanel />
      <div className="card">
        <div className="label">Print check {design ? (design.quality === "final" ? "· final" : "· preview") : ""}</div>
        {v ? (
          <ul className="checks">
            {v.checks?.map((c) => (
              <li key={c.name} className={c.pass ? "" : "fail"}>
                <span>
                  {CHECK_LABELS[c.name] ?? c.name}
                  {c.name === "min_wall_mm" && c.value != null ? <span className="hint"> {c.value.toFixed(1)} mm</span> : null}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <div className="hint">waiting for the first shell…</div>
        )}
      </div>
      {design && (
        <Stats>
          <BigStat size="mid" value={design.metrics.grams.toFixed(0)} unit="g" label="PLA mass" />
          <BigStat size="mid" value={design.metrics.volume_cm3.toFixed(0)} unit="cm³" label="Volume" />
        </Stats>
      )}
    </>
  );
}
