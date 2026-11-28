import { session } from "../app/session";
import type { DesignParams } from "../net/protocol";
import { useStore } from "../state/store";

interface SliderDef {
  label: string;
  min: number;
  max: number;
  step: number;
  unit: string;
  get(p: DesignParams): number;
  set(v: number, p: DesignParams): Partial<DesignParams>;
}

export const SLIDERS: SliderDef[] = [
  {
    label: "Thickness",
    min: 1.6,
    max: 4,
    step: 0.1,
    unit: "mm",
    get: (p) => p.thickness_mm ?? 2.4,
    set: (v) => ({ thickness_mm: v }),
  },
  {
    label: "Gap to skin",
    min: 0.4,
    max: 3,
    step: 0.1,
    unit: "mm",
    get: (p) => p.gap_mm ?? 1,
    set: (v) => ({ gap_mm: v }),
  },
  {
    label: "Support ↔ airflow",
    min: 0,
    max: 1,
    step: 0.05,
    unit: "",
    get: (p) => p.vents?.airflow ?? 0.5,
    set: (v, p) => ({ vents: { ...p.vents, airflow: v } as DesignParams["vents"] }),
  },
];

export function SliderPanel({ defs = SLIDERS }: { defs?: SliderDef[] }) {
  const params = useStore((s) => s.params);
  return (
    <div className="card" style={{ display: "grid", gap: "0.6em" }}>
      {defs.map((d) => {
        const v = d.get(params);
        return (
          <label key={d.label} className="slider">
            <span>{d.label}</span>
            <span className="val">
              {d.unit ? v.toFixed(1) : `${Math.round(v * 100)}%`} {d.unit}
            </span>
            <input
              type="range"
              min={d.min}
              max={d.max}
              step={d.step}
              value={v}
              onChange={(e) => session.sliderInput(d.set(Number(e.target.value), useStore.getState().params))}
              onPointerUp={() => session.sliderRelease()}
              onKeyUp={(e) => {
                if (e.key.startsWith("Arrow")) session.sliderRelease();
              }}
            />
          </label>
        );
      })}
    </div>
  );
}
