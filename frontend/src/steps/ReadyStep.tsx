import { useEffect, useState } from "react";

import { session } from "../app/session";
import { useStore } from "../state/store";
import { Key } from "../ui/common";
import { Qr, type NetInfo } from "./ArStep";

/** Phone upload over Wi-Fi: scan the QR with the iPhone, send the Record3D export, it replays here. */
function PhoneImport() {
  const [net, setNet] = useState<NetInfo | null>(null);
  useEffect(() => {
    fetch("/api/net")
      .then((r) => (r.ok ? r.json() : null))
      .then(setNet)
      .catch(() => setNet(null));
  }, []);
  const ip = net?.ips[0];
  return (
    <div className="card">
      <div className="label">Send a scan from your phone · no cable</div>
      {net?.lan && ip ? (
        <div style={{ display: "flex", gap: "0.9em", alignItems: "center", marginTop: "0.5em" }}>
          <div style={{ flex: "0 0 7.5em" }}>
            <Qr text={`http://${ip}:${net.port}/upload`} label={`${ip}:${net.port}/upload`} size={150} />
          </div>
          <p className="hint" style={{ margin: 0 }}>
            Point the iPhone camera at the code, then send the Stray Scanner .zip (or a Record3D .r3d). It plays
            here when you press Start scan. Phone and laptop must be on the same Wi-Fi (a phone hotspot works).
          </p>
        </div>
      ) : (
        <p className="hint" style={{ margin: "0.4em 0 0" }}>
          To send scans from a phone, restart the app with <code>--host 0.0.0.0</code> and put the phone and laptop on
          the same Wi-Fi.
        </p>
      )}
    </div>
  );
}

export function ReadyStep() {
  const conn = useStore((s) => s.conn);
  const mode = useStore((s) => s.mode);
  const transport = useStore((s) => s.transport);
  const recordings = useStore((s) => s.recordings);
  const recording = useStore((s) => s.recording);
  const fromPhone = !!recording && !recording.startsWith("demo/");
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
