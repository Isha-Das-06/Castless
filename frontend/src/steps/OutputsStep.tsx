import { useEffect } from "react";

import { session } from "../app/session";
import { firstScanFinal, useStore } from "../state/store";
import { BigStat, Key, Stats } from "../ui/common";
import { FinalSplintPending } from "../ui/DesignStatus";

export function OutputsStep() {
  const final = useStore(firstScanFinal);
  const out = useStore((s) => s.outputs);
  // after a rescan the newest print-quality splint is the rescan's: build the first scan's instead
  const needFirst = useStore((s) => !!s.scanA && !firstScanFinal(s));
  useEffect(() => {
    if (needFirst) session.sliderRelease();
  }, [needFirst]);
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
        <FinalSplintPending what="the print files" />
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
          <Stats>
            <BigStat size="mid" value={Math.round(out.slicer.print_min)} unit="min" label="Print time (est.)" />
            <BigStat size="mid" value={out.slicer.grams.toFixed(0)} unit="g" label="PLA" />
            <BigStat size="mid" value={out.distortion_p95_pct.toFixed(1)} unit="%" label="Pattern distortion p95" />
          </Stats>
          <div className="paper">
            <img src={url(out.pattern_svg_url)} alt="flat pattern" style={{ maxHeight: "34vh", maxWidth: "100%" }} />
          </div>
          <div className="hint">Flat pattern prints 1:1 with a 50 mm check square.</div>
          <div className="label" style={{ marginBottom: "-0.5em" }}>Download</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: "0.4em" }}>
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
      <div className="label" style={{ marginBottom: "-0.5em" }}>3D view</div>
      <div style={{ display: "flex", gap: "0.35em", flexWrap: "wrap" }}>
        {(["pattern", "slicer", "unroll"] as const).map((v) => (
          <button key={v} className={`tab ${view === v ? "on" : ""}`} onClick={() => useStore.setState({ outputsView: v })}>
            {v === "pattern" ? "Splint" : v === "slicer" ? "Slicer sweep" : "Unroll"}
          </button>
        ))}
      </div>
      <p className="hint shortcuts">
        <Key k="Space" /> regenerate outputs
      </p>
    </>
  );
}
