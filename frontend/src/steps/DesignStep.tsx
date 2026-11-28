import { useEffect, useRef, useState } from "react";

import { session } from "../app/session";
import type { DesignParams } from "../net/protocol";
import { useStore } from "../state/store";
import { Key, Legend } from "../ui/common";
import { SliderPanel, SLIDERS } from "../ui/SliderPanel";
import { STICKERS, StickerIcon, type StickerDesign } from "../ui/stickers";

const PATTERNS = ["voronoi", "honeycomb", "stars", "scales", "marker"] as const;
const PATTERN_LABEL: Record<(typeof PATTERNS)[number], string> = {
  voronoi: "Leaf",
  honeycomb: "Honeycomb",
  stars: "Stars",
  scales: "Scales",
  marker: "My drawing",
};

export function DesignStep() {
  const params = useStore((s) => s.params);
  const placing = useStore((s) => s.placing);
  const comfort = useStore((s) => s.comfort);
  const after = useStore((s) => s.comfortAfter);
  const stamps = useStore((s) => s.stamps);
  const detected = useStore((s) => s.detected);
  const [name, setName] = useState(params.name?.text ?? "");
  const nameTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (nameTimer.current) clearTimeout(nameTimer.current);
  }, []);

  const setPattern = (pattern: (typeof PATTERNS)[number]) =>
    session.designChange({ vents: { ...params.vents, on: true, pattern } as DesignParams["vents"] });

  const stickers = params.stickers ?? [];
  return (
    <>
      <h2>Make it yours</h2>
      <div className="label" style={{ marginBottom: "-0.5em" }}>Vent pattern</div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35em" }} role="group" aria-label="vent pattern">
        {PATTERNS.map((p) => (
          <button key={p} className={`tab ${params.vents?.pattern === p ? "on" : ""}`} onClick={() => setPattern(p)}>
            {PATTERN_LABEL[p]}
          </button>
        ))}
      </div>
      <SliderPanel defs={[SLIDERS[2]]} title="Ventilation" />
      <label className="card" style={{ display: "grid", gap: "0.3em" }}>
        <span className="label">Name on the splint</span>
        <input
          value={name}
          maxLength={24}
          placeholder="your name"
          onKeyDown={(e) => e.stopPropagation()}
          onChange={(e) => {
            const text = e.target.value.replace(/[^\p{L}\p{N} '\-!]/gu, "");
            setName(text);
            if (nameTimer.current) clearTimeout(nameTimer.current);
            nameTimer.current = setTimeout(
              () => session.designChange({ name: { ...params.name, text } as DesignParams["name"] }),
              500,
            );
          }}
          className="field"
        />
      </label>
      <div className="card">
        <div className="label">Stickers</div>
        <div className="hint" style={{ margin: "0.3em 0 0.5em" }}>
          {placing ? `Click the splint (or pinch on it, hand tracking H) to place the ${placing}.` : "Pick a sticker, then click the splint (or stamp it on the arm)."}
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: "0.35em" }}>
          {STICKERS.map((d) => (
            <button
              key={d}
              className={`tab ${placing === d ? "on" : ""}`}
              style={{ padding: "0.3em", display: "grid", placeItems: "center" }}
              onClick={() => useStore.setState({ placing: placing === d ? null : d })}
              aria-label={`${d} sticker`}
            >
              <StickerIcon design={d as StickerDesign} size={34} />
            </button>
          ))}
        </div>
        <div style={{ display: "flex", gap: "0.4em", marginTop: "0.4em", flexWrap: "wrap" }}>
          <button
            className="action secondary"
            disabled={!placing}
            onClick={() => {
              if (!placing) return;
              session.send({ type: "sticker.arm", sticker_id: `st${Date.now() % 1e6}`, design: placing });
            }}
          >
            Stamp on the arm (phone)
          </button>
          {stickers.length > 0 && (
            <button className="action secondary" onClick={() => session.designChange({ stickers: [] })}>
              Clear stickers ({stickers.length})
            </button>
          )}
        </div>
        {stamps.length > 0 && <div className="hint">{stamps.length} stamped with the phone</div>}
        {(detected?.items.length ?? 0) > 0 && (
          <button className="action secondary" style={{ marginTop: "0.4em" }} onClick={() => session.useDetected()}>
            Use the {detected!.items.length} stickers found on the arm
          </button>
        )}
        {detected?.strokes_url && <div className="hint">Marker drawing found: pick “My drawing”.</div>}
      </div>
      <div className="card" style={{ display: "flex", gap: "0.4em", alignItems: "center", flexWrap: "wrap" }}>
        <span className="label" style={{ marginRight: "auto" }}>
          Pressure map <Key k="P" />
        </span>
        <button className={`tab ${comfort && !after ? "on" : ""}`} onClick={() => useStore.setState({ comfort: true, comfortAfter: false })}>
          before
        </button>
        <button className={`tab ${comfort && after ? "on" : ""}`} onClick={() => useStore.setState({ comfort: true, comfortAfter: true })}>
          after relief
        </button>
        {comfort && <button className="tab" onClick={() => useStore.setState({ comfort: false })}>off</button>}
      </div>
      {comfort && <Legend kind="pressure" />}
    </>
  );
}
