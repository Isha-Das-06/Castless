import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { session } from "../app/session";

import { keyEvents } from "../app/keyboard";
import { firstScanFinal, useStore } from "../state/store";
import { Key } from "../ui/common";
import { FinalSplintPending } from "../ui/DesignStatus";

export interface NetInfo {
  ips: string[];
  port: number;
  lan?: boolean;
  wifi: { ssid: string; password: string; security: string };
}

const TIERS = [
  { name: "Public HTTPS host", note: "Optional. Puts the judge's arm mesh in the cloud: say so." },
  { name: "Travel router + QR", note: "Join the wifi, then open the URL. Quick Look / Scene Viewer." },
  { name: "Team phone", note: "Hand over the team's phone with the page already open." },
  { name: "Screen recording", note: "Play the recorded AR clip." },
];

/** WIFI: QR payload; special characters are escaped per the de-facto spec. */
export function wifiPayload(ssid: string, password: string, security = "WPA"): string {
  const esc = (s: string) => s.replace(/([\\;,:"])/g, "\\$1");
  return `WIFI:T:${security};S:${esc(ssid)};P:${esc(password)};;`;
}

export function Qr({ text, label, size = 220 }: { text: string; label: string; size?: number }) {
  const [src, setSrc] = useState<string>("");
  useEffect(() => {
    QRCode.toDataURL(text, { margin: 1, width: 360, color: { dark: "#14171C", light: "#FFFFFF" } })
      .then(setSrc)
      .catch(() => setSrc(""));
  }, [text]);
  return (
    <figure style={{ margin: 0, textAlign: "center" }}>
      {src && <img src={src} alt={label} style={{ width: "100%", maxWidth: size, borderRadius: 6, background: "#fff", padding: 6 }} />}
      <figcaption className="hint" style={{ fontFamily: "var(--mono)", fontSize: "0.75em", marginTop: "0.4em", wordBreak: "break-all" }}>
        {label}
      </figcaption>
    </figure>
  );
}

export function ArStep() {
  const final = useStore(firstScanFinal);
  const tier = useStore((s) => s.arTier);
  // after a rescan the newest print-quality splint is the rescan's: build the first scan's instead
  const needFirst = useStore((s) => !!s.scanA && !firstScanFinal(s));
  useEffect(() => {
    if (needFirst) session.sliderRelease();
  }, [needFirst]);
  const [net, setNet] = useState<NetInfo | null>(null);
  useEffect(() => {
    fetch("/api/net")
      .then((r) => (r.ok ? r.json() : null))
      .then(setNet)
      .catch(() => setNet(null));
  }, []);
  useEffect(() => {
    const on = () => useStore.setState({ arTier: (useStore.getState().arTier + 1) % TIERS.length });
    keyEvents.addEventListener("qr", on);
    return () => keyEvents.removeEventListener("qr", on);
  }, []);
  const ip = net?.ips[0] ?? location.hostname;
  const url = final?.design_id ? `http://${ip}:${net?.port ?? location.port}/ar/${final.design_id}` : null;
  return (
    <>
      <h2>AR</h2>
      <p className="lede">The splint at true scale on the judge's phone. It places the splint; it does not track the arm.</p>
      <div className="card">
        <div className="label" style={{ display: "flex", justifyContent: "space-between" }}>
          <span>Delivery · tier {tier}</span>
          <Key k="Q" />
        </div>
        <div style={{ marginTop: "0.3em", fontWeight: 500 }}>{TIERS[tier].name}</div>
        <div className="hint">{TIERS[tier].note}</div>
      </div>
      {!final?.design_id ? (
        <FinalSplintPending what="AR" />
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.6em" }}>
          {net?.wifi.ssid ? (
            <Qr text={wifiPayload(net.wifi.ssid, net.wifi.password, net.wifi.security)} label={`wifi: ${net.wifi.ssid}`} />
          ) : (
            <div className="hint">Set CASTLESS_WIFI_SSID / CASTLESS_WIFI_PASS for the wifi QR.</div>
          )}
          {url && <Qr text={url} label={url.replace(/^https?:\/\//, "")} />}
        </div>
      )}
    </>
  );
}
