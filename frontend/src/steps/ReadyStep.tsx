import { session } from "../app/session";
import { useStore } from "../state/store";
import { Key } from "../ui/common";

export function ReadyStep() {
  const conn = useStore((s) => s.conn);
  const mode = useStore((s) => s.mode);
  const transport = useStore((s) => s.transport);
  const recordings = useStore((s) => s.recordings);
  return (
    <>
      <h2>Rest your forearm on the table</h2>
      <p className="lede">Palm down, fingers relaxed. The phone sweeps slowly from the elbow to the knuckles.</p>
      <div className="card">
        <div className="label">Tip: scan the palm side too</div>
        <p style={{ margin: "0.4em 0 0", fontSize: "0.92em" }}>
          Rest the arm on two books or mugs, one under the elbow and one under the hand, then tilt the phone and sweep
          underneath. Flat on the table also works: the hidden palm side is then estimated.
        </p>
      </div>
      <div className="card">
        <div className="label">System</div>
        <dl className="kv" style={{ marginTop: "0.5em" }}>
          <dt>Server</dt>
          <dd>{conn === "open" ? "Connected" : conn}</dd>
          <dt>Source</dt>
          <dd>{transport === "replay" ? "Canned demo data" : mode === "live" ? "iPhone (Record3D)" : "Recorded scan"}</dd>
          {mode === "replay" && transport === "ws" && (
            <>
              <dt>Recordings</dt>
              <dd>{recordings.length || "none yet"}</dd>
            </>
          )}
        </dl>
      </div>
      <button className="action" onClick={() => session.mainAction("ready")} disabled={conn !== "open"}>
        Start scan <Key k="Space" />
      </button>
      <p className="hint shortcuts">
        <Key k="D" /> live / recorded &nbsp; <Key k="X" /> canned replay &nbsp; <Key k="1" />–<Key k="9" /> steps
      </p>
    </>
  );
}
