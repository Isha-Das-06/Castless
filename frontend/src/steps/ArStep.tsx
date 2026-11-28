import QRCode from "qrcode";
import { useEffect, useState } from "react";

import { keyEvents } from "../app/keyboard";
import { session } from "../app/session";
import { useStore } from "../state/store";
import { Key } from "../ui/common";

interface NetInfo {
  ips: string[];
  port: number;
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

function Qr({ text, label }: { text: string; label: string }) {
  const [src, setSrc] = useState<string>("");
  useEffect(() => {
    QRCode.toDataURL(text, { margin: 1, width: 360, color: { dark: "#14171C", light: "#FFFFFF" } })
      .then(setSrc)
      .catch(() => setSrc(""));
  }, [text]);
  return (
    <figure style={{ margin: 0, textAlign: "center" }}>
      {src && <img src={src} alt={label} style={{ width: "100%", maxWidth: 240, borderRadius: 12 }} />}
      <figcaption className="hint">{label}</figcaption>
    </figure>
  );
}

export function ArStep() {
  const final = useStore((s) => s.finalDesign);
  const tier = useStore((s) => s.arTier);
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
        <b>Tier {tier}: {TIERS[tier].name}</b> <Key k="Q" />
        <div className="hint">{TIERS[tier].note}</div>
      </div>
      {!final?.design_id ? (
        <button className="action" onClick={() => session.sliderRelease()}>
          Make the final splint <Key k="Space" />
        </button>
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
