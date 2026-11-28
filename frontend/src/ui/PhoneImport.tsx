import { useEffect, useState } from "react";

import { Qr, type NetInfo } from "../steps/ArStep";

/**
 * Phone upload over Wi-Fi: scan the QR with the iPhone, send the Stray Scanner .zip (or a Record3D
 * .r3d); it replays here. ``label`` "B" opens the page with "Rescan" already selected.
 */
export function PhoneImport({ label = "A" }: { label?: "A" | "B" }) {
  const [net, setNet] = useState<NetInfo | null>(null);
  useEffect(() => {
    fetch("/api/net")
      .then((r) => (r.ok ? r.json() : null))
      .then(setNet)
      .catch(() => setNet(null));
  }, []);
  const ip = net?.ips[0];
  const rescan = label === "B";
  return (
    <div className="card">
      <div className="label">
        {rescan ? "Send the rescan from your phone · no cable" : "Send a scan from your phone · no cable"}
      </div>
      {net?.lan && ip ? (
        <div style={{ display: "flex", gap: "0.9em", alignItems: "center", marginTop: "0.5em" }}>
          <div style={{ flex: "0 0 7.5em" }}>
            <Qr text={`http://${ip}:${net.port}/upload?label=${label}`} label={`${ip}:${net.port}/upload`} size={150} />
          </div>
          <p className="hint" style={{ margin: 0 }}>
            {rescan
              ? "Record the same arm with a snug sleeve on the forearm (hand bare), then point the iPhone camera at the code and send it. \"Rescan\" is already selected."
              : "Point the iPhone camera at the code, then send the Stray Scanner .zip (or a Record3D .r3d). It plays here when you press Start scan."}{" "}
            Phone and laptop must be on the same Wi-Fi (a phone hotspot works).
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
