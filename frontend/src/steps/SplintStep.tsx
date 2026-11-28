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

/** The measured number behind each check, so it visibly follows the sliders. */
function detail(name: string, value: number | null | undefined, median?: number | null): string {
  if (value == null) return "";
  if (name === "min_wall_mm") {
    return median ? ` ${median.toFixed(1)} mm · thinnest ${value.toFixed(1)} mm` : ` thinnest ${value.toFixed(1)} mm`;
  }
  if (name === "thin_area_pct") return ` ${value.toFixed(1)} % below 80 % of the wall`;
  return "";
}

export function SplintStep() {
  const design = useStore((s) => s.design);
  const params = useStore((s) => s.params);
  const v = design?.validation;
  const gap = params.gap_mm ?? 1;
  // remounts (and so replays the highlight) whenever a new splint arrives
  const flashKey = `${design?.req_id ?? "none"}-${design?.quality ?? ""}`;
  return (
    <>
      <h2>Splint</h2>
      <p className="lede">Dorsal 200° shell, {gap.toFixed(1)} mm off the skin, trimmed at the knuckles with a thumb cut-out.</p>
      <p className="hint" style={{ margin: 0 }}>
        <i className="swatch" style={{ background: "var(--sky)" }} />
        Faint blue under the arm is the palm side, estimated (the table hides it). The splint is open there on purpose:
        straps hold it on, so it slides on and off without a cast saw.
      </p>
      <SliderPanel />
      {design && (
        <div key={flashKey} className="flash-wrap">
          <Stats>
            <BigStat size="mid" value={design.metrics.grams.toFixed(0)} unit="g" label="PLA mass" />
            <BigStat size="mid" value={design.metrics.volume_cm3.toFixed(0)} unit="cm³" label="Volume" />
            <BigStat size="mid" value={(v?.median_wall_mm ?? 0).toFixed(1)} unit="mm" label="Wall" />
          </Stats>
        </div>
      )}
      <div className="card">
        <div className="label">Print check {design ? (design.quality === "final" ? "· final" : "· preview") : ""}</div>
        {v ? (
          <ul key={flashKey} className="checks flash-wrap">
            {v.checks?.map((c) => (
              <li key={c.name} className={c.pass ? "" : "fail"}>
                <span>
                  {CHECK_LABELS[c.name] ?? c.name}
                  <span className="hint">{detail(c.name, c.value, v.median_wall_mm)}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <div className="hint">waiting for the first shell…</div>
        )}
      </div>
    </>
  );
}
