import { session } from "../app/session";
import { useStore } from "../state/store";
import { Key } from "../ui/common";
import { PhoneImport } from "../ui/PhoneImport";

export function ReadyStep() {
  const conn = useStore((s) => s.conn);
  const mode = useStore((s) => s.mode);
  const transport = useStore((s) => s.transport);
  const recordings = useStore((s) => s.recordings);
  const recording = useStore((s) => s.recording);
  const fromPhone = !!recording && !recording.startsWith("demo/");
  return (
    <>
      <div className="label" style={{ color: "var(--vermilion)" }}>Castless</div>
      <h2 className="opener">One phone video in.<br />A custom splint out.</h2>
      <p className="lede">
        No plaster, no casting room. The video on the left becomes a breathable, 3D-printable wrist splint shaped to
        this arm, and when the swelling changes, a rescan refits it.
      </p>
      <ol className="flow" aria-label="What happens">
        <li>Scan</li>
        <li>Splint</li>
        <li>Fit</li>
        <li>Rescan</li>
        <li>Print</li>
      </ol>
      <div className="card">
        <div className="label">System</div>
        <dl className="kv" style={{ marginTop: "0.5em" }}>
          <dt>Server</dt>
          <dd>{conn === "open" ? "Connected" : conn}</dd>
          <dt>Source</dt>
          <dd>{transport === "replay" ? "Canned demo data" : mode === "live" ? "iPhone (Record3D)" : "Recorded scan"}</dd>
          {mode === "replay" && transport === "ws" && (
            <>
              <dt>Next scan plays</dt>
              <dd style={fromPhone ? { color: "var(--green)" } : undefined}>
                {fromPhone ? "your phone upload" : recordings.length ? "a stored recording" : "nothing yet"}
              </dd>
            </>
          )}
        </dl>
      </div>
      {mode === "replay" && transport === "ws" && <PhoneImport />}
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
