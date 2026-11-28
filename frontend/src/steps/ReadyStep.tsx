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
      <p className="lede">Palm down, fingers relaxed. The phone sweeps over the arm; the table hides the palm side.</p>
      <div className="card">
        <div>
          Server: <b>{conn}</b>
        </div>
        <div>
          Source: <b>{transport === "replay" ? "canned demo data" : mode === "live" ? "iPhone (Record3D)" : "recorded scan"}</b>
        </div>
        {mode === "replay" && transport === "ws" && (
          <div className="hint">{recordings.length ? `${recordings.length} recordings available` : "no recordings yet"}</div>
        )}
      </div>
      <button className="action" onClick={() => session.mainAction("ready")} disabled={conn !== "open"}>
        Start scan <Key k="Space" />
      </button>
      <p className="hint">
        <Key k="D" /> live / recorded · <Key k="X" /> panic replay · <Key k="1" />–<Key k="9" /> steps
      </p>
    </>
  );
}
