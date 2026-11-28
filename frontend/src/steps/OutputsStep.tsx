import { useEffect } from "react";

import { session } from "../app/session";
import { useStore } from "../state/store";
import { BigStat, Key } from "../ui/common";

export function OutputsStep() {
  const final = useStore((s) => s.finalDesign);
  const out = useStore((s) => s.outputs);
  const progress = useStore((s) => s.progress);
  const view = useStore((s) => s.outputsView);

  // entering the step with a final design and no outputs asks for them
  useEffect(() => {
    if (final?.design_id && (!out || out.design_id !== final.design_id)) {
      session.send({ type: "outputs.request", design_id: final.design_id });
    }
  }, [final?.design_id, out]);

  if (!final?.design_id) {
    return (
      <>
        <h2>Outputs</h2>
        <p className="lede">Release a slider (or press Space on the Splint step) to make the final splint.</p>
        <button className="action" onClick={() => session.sliderRelease()}>
          Make the final splint
        </button>
      </>
    );
  }
  const base = `/api/designs/${final.design_id}`;
  const url = (u: string | null | undefined) => session.url(u) ?? "#";
  const stl = final.stl_url ?? `${base}/shell.stl`;
  const threeMf = stl.replace(/shell\.stl$/, "shell.3mf");
  return (
    <>
      <h2>Outputs</h2>
      {!out ? (
        <div className="hint">{progress ? `${progress.label}…` : "Preparing the pattern…"}</div>
      ) : (
        <>
          <div style={{ display: "flex", gap: "1.2em", flexWrap: "wrap" }}>
            <BigStat size="mid" value={Math.round(out.slicer.print_min)} unit="min" label="print time (estimate)" />
            <BigStat size="mid" value={out.slicer.grams.toFixed(0)} unit="g" label="PLA" />
          </div>
          <div className="card" style={{ background: "#F4F1EA", textAlign: "center" }}>
            <img src={url(out.pattern_svg_url)} alt="flat pattern" style={{ maxHeight: "34vh", maxWidth: "100%" }} />
          </div>
          <div className="hint">
            Pattern area distortion p95 {out.distortion_p95_pct.toFixed(1)} % · printed 1:1 with a 50 mm check square
          </div>
          <div style={{ display: "flex", gap: "0.4em", flexWrap: "wrap" }}>
            <a className="action" href={url(out.pdf_url)} download>
              PDF
            </a>
            <a className="action secondary" href={url(out.dxf_url)} download>
              DXF
            </a>
            <a className="action secondary" href={url(stl)} download>
              STL
            </a>
            <a className="action secondary" href={url(threeMf)} download>
              3MF
            </a>
          </div>
        </>
      )}
      <div style={{ display: "flex", gap: "0.4em" }}>
        {(["pattern", "slicer", "unroll"] as const).map((v) => (
          <button key={v} className={`tab ${view === v ? "on" : ""}`} onClick={() => useStore.setState({ outputsView: v })}>
            {v === "pattern" ? "Splint" : v === "slicer" ? "Slicer sweep" : "Unroll"}
          </button>
        ))}
      </div>
      <p className="hint">
        <Key k="Space" /> regenerate outputs
      </p>
    </>
  );
}
