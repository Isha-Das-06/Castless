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
      <p className="hint" style={{ marginTop: "auto", fontSize: "0.8em" }}>
        The palm side is estimated automatically. Optional: prop the arm on two books to scan it for real.
      </p>
      <p className="hint shortcuts" style={{ marginTop: 0 }}>
        <Key k="D" /> live / recorded &nbsp; <Key k="X" /> canned replay &nbsp; <Key k="1" />–<Key k="9" /> steps
      </p>
    </>
  );
}
