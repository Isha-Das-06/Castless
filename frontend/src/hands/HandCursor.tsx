import { useEffect, useRef, useState } from "react";

import { engineRef } from "../app/Viewport";
import { useStore } from "../state/store";
import { GestureEngine } from "./gestures";
import { HandTracker } from "./HandTracker";
import { StickerIcon, type StickerDesign } from "../ui/stickers";
import { mouseActive, PointerBus, clickCanvasAt } from "./pointerBus";

/**
 * H: hand tracking on/off (Design step only). C: webcam mini-window. The cursor is violet (interactive),
 * with a dwell ring; a pinch clicks, an open palm held 300 ms orbits the arm.
 */
export function HandCursor() {
  const on = useStore((s) => s.handTracking && s.step === "design");
  const webcam = useStore((s) => s.webcam);
  const [cur, setCur] = useState<{ x: number; y: number; dwell: number; pinch: boolean; seen: boolean; drag: string | null } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const videoHost = useRef<HTMLDivElement>(null);
  const tracker = useRef<HandTracker | null>(null);

  useEffect(() => {
    if (!on) return;
    const tr = new HandTracker();
    tracker.current = tr;
    const gest = new GestureEngine();
    const bus = new PointerBus(
      (dx) => {
      const c = engineRef?.rig.controls;
      if (c) {
        // orbit around the target by the hand's horizontal motion
        const off = c.object.position.clone().sub(c.target);
        off.applyAxisAngle(c.object.up, -dx * Math.PI * 1.5);
        c.object.position.copy(c.target).add(off);
      }
      },
      clickCanvasAt, // drop / pinch on the 3D view = a click there (places the picked sticker)
      (what) => useStore.setState({ placing: what }), // grabbed a sticker from the tray
    );
    tr.onHand = (lm, t) => {
      gest.follow = bus.dragging !== null; // a carried sticker follows the hand
      const g = gest.update(lm, t);
      if (mouseActive()) {
        setCur(null);
        return;
      }
      const out = bus.update(g, t);
      setCur({ x: out.x, y: out.y, dwell: out.dwell, pinch: g.pinching, seen: g.present, drag: out.dragging });
    };
    let alive = true;
    void tr.start().then((ok) => {
      if (!alive) return;
      if (!ok) setErr(tr.error ?? "camera unavailable");
      else setReady(true);
    });
    return () => {
      alive = false;
      tr.stop();
      tracker.current = null;
      setCur(null);
      setReady(false);
    };
  }, [on]);

  // put the live video into the mini-window whenever both exist (C can open it before or after the
  // camera has started)
  useEffect(() => {
    const host = videoHost.current;
    const v = tracker.current?.video;
    if (!ready || !webcam || !host || !v) return;
    Object.assign(v.style, { width: "100%", height: "100%", objectFit: "cover", display: "block" });
    if (v.parentElement !== host) host.appendChild(v);
    void v.play().catch(() => {});
  }, [ready, webcam, on]);

  return (
    <>
      {on && webcam && (
        <div
          ref={videoHost}
          className="card"
          style={{ position: "fixed", left: "1em", bottom: "3.4em", width: 240, height: 180, padding: 0, overflow: "hidden", transform: "scaleX(-1)", zIndex: 20 }}
          aria-label="webcam"
        />
      )}
      {on && err && (
        <div className="toast" style={{ position: "fixed", left: "1em", bottom: "15em", zIndex: 20 }}>
          <span className="code">E_NO_HAND</span>Hand tracking: {err}
        </div>
      )}
      {cur && cur.seen && cur.drag && (
        <div style={{ position: "fixed", left: cur.x - 36, top: cur.y - 36, pointerEvents: "none", zIndex: 31, filter: "drop-shadow(0 4px 8px #0008)" }}>
          <StickerIcon design={cur.drag as StickerDesign} size={72} />
        </div>
      )}
      {cur && cur.seen && !cur.drag && (
        <svg
          width={64}
          height={64}
          style={{ position: "fixed", left: cur.x - 32, top: cur.y - 32, pointerEvents: "none", zIndex: 30 }}
          aria-hidden
        >
          <circle cx={32} cy={32} r={cur.pinch ? 9 : 13} fill="var(--violet)" opacity={0.85} />
          <circle cx={32} cy={32} r={26} fill="none" stroke="var(--border)" strokeWidth={5} />
          <circle
            cx={32}
            cy={32}
            r={26}
            fill="none"
            stroke="var(--violet)"
            strokeWidth={5}
            strokeDasharray={`${2 * Math.PI * 26 * cur.dwell} 999`}
            transform="rotate(-90 32 32)"
          />
        </svg>
      )}
    </>
  );
}
