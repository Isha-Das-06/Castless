import { useEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";

import { session } from "../app/session";
import type { DesignParams } from "../net/protocol";
import { useStore } from "../state/store";
import { Key, Legend } from "../ui/common";
import { SliderPanel, SLIDERS } from "../ui/SliderPanel";
import { clickCanvasAt } from "../hands/pointerBus";
import { STICKERS, StickerIcon, type StickerDesign } from "../ui/stickers";

const DRAG_PX = 8;

/** Mouse drag of a sticker from the tray: drop it on the 3D view to place it there. */
function useStickerDrag() {
  const [ghost, setGhost] = useState<{ d: StickerDesign; x: number; y: number } | null>(null);
  const justDragged = useRef(false);
  const start = (d: StickerDesign, e: RPointerEvent) => {
    if (e.button !== 0) return;
    const x0 = e.clientX;
    const y0 = e.clientY;
    let dragging = false;
    const move = (ev: PointerEvent) => {
      if (!dragging && Math.hypot(ev.clientX - x0, ev.clientY - y0) < DRAG_PX) return;
      if (!dragging) {
        dragging = true;
        useStore.setState({ placing: d });
      }
      setGhost({ d, x: ev.clientX, y: ev.clientY });
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!dragging) return;
      setGhost(null);
      justDragged.current = true;
      setTimeout(() => (justDragged.current = false), 0);
      clickCanvasAt(ev.clientX, ev.clientY);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  return { ghost, start, justDragged };
}

const PATTERNS = ["voronoi", "honeycomb", "stars", "scales", "marker"] as const;
const PATTERN_LABEL: Record<(typeof PATTERNS)[number], string> = {
  voronoi: "Leaf",
  honeycomb: "Honeycomb",
  stars: "Stars",
  scales: "Scales",
  marker: "My drawing",
};

/** Clear every sticker, on the page and on the server (phone-stamped ones included). */
export function clearStickers(): void {
  session.send({ type: "sticker.clear" });
  useStore.setState({ stamps: [], placing: null });
  session.designChange({ stickers: [] });
}

/** Take the newest sticker off again. */
export function undoSticker(): boolean {
  const list = useStore.getState().params.stickers ?? [];
  const last = list[list.length - 1];
  if (!last) return false;
  session.send({ type: "sticker.clear", ids: [last.id] as [string] });
  const s = useStore.getState();
  if (last.source === "phone" && s.stamps.length) useStore.setState({ stamps: s.stamps.slice(0, -1) });
  session.designChange({ stickers: list.slice(0, -1) as DesignParams["stickers"] });
  return true;
}

export function DesignStep() {
  const params = useStore((s) => s.params);
  const placing = useStore((s) => s.placing);
  const comfort = useStore((s) => s.comfort);
  const after = useStore((s) => s.comfortAfter);
  const stamps = useStore((s) => s.stamps);
  const detected = useStore((s) => s.detected);
  const [name, setName] = useState(params.name?.text ?? "");
  const nameTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (nameTimer.current) clearTimeout(nameTimer.current);
  }, []);

  const setPattern = (pattern: (typeof PATTERNS)[number]) =>
    session.designChange({ vents: { ...params.vents, on: true, pattern } as DesignParams["vents"] });

  const stickers = params.stickers ?? [];
  const drag = useStickerDrag();

  // Ctrl+Z / Cmd+Z: undo the last sticker (not while typing the name)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== "z") return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      undoSticker();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
  return (
    <>
      <h2>Make it yours</h2>
      <div className="label" style={{ marginBottom: "-0.5em" }}>Vent pattern</div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35em" }} role="group" aria-label="vent pattern">
        {PATTERNS.map((p) => (
          <button key={p} className={`tab ${params.vents?.pattern === p ? "on" : ""}`} onClick={() => setPattern(p)}>
            {PATTERN_LABEL[p]}
          </button>
        ))}
      </div>
      <SliderPanel defs={[SLIDERS[2]]} title="Ventilation" />
      <label className="card" style={{ display: "grid", gap: "0.3em" }}>
        <span className="label">Name on the splint</span>
        <input
          value={name}
          maxLength={24}
          placeholder="your name"
          onKeyDown={(e) => e.stopPropagation()}
          onChange={(e) => {
            const text = e.target.value.replace(/[^\p{L}\p{N} '\-!]/gu, "");
            setName(text);
            if (nameTimer.current) clearTimeout(nameTimer.current);
            nameTimer.current = setTimeout(
              () => session.designChange({ name: { ...params.name, text } as DesignParams["name"] }),
              500,
            );
          }}
          className="field"
        />
      </label>
      <div className="card">
        <div className="label">Stickers</div>
        <div className="hint" style={{ margin: "0.3em 0 0.5em" }}>
          {placing
            ? `Click the splint to place the ${placing}.`
            : "Drag a sticker onto the splint. With hand tracking (H): pinch a sticker, move your hand, let go on the splint."}
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: "0.35em" }}>
          {STICKERS.map((d) => (
            <button
              key={d}
              className={`tab ${placing === d ? "on" : ""}`}
              style={{ padding: "0.3em", display: "grid", placeItems: "center", cursor: "grab", touchAction: "none" }}
              data-grab={d}
              onPointerDown={(e) => drag.start(d as StickerDesign, e)}
              onClick={() => {
                if (drag.justDragged.current) return;
                useStore.setState({ placing: placing === d ? null : d });
              }}
              aria-label={`${d} sticker`}
              title='Drag onto the splint'
            >
              <StickerIcon design={d as StickerDesign} size={34} />
            </button>
          ))}
        </div>
        <div style={{ display: "flex", gap: "0.4em", marginTop: "0.4em", flexWrap: "wrap" }}>
          <button
            className="action secondary"
            disabled={!placing}
            onClick={() => {
              if (!placing) return;
              session.send({ type: "sticker.arm", sticker_id: `st${Date.now() % 1e6}`, design: placing });
            }}
          >
            Stamp on the arm (phone)
          </button>
          {stickers.length > 0 && (
            <button className="action secondary" onClick={() => undoSticker()} title="Ctrl+Z">
              Undo last sticker
            </button>
          )}
          {(stickers.length > 0 || stamps.length > 0) && (
            <button className="action secondary" onClick={clearStickers}>
              Clear stickers ({Math.max(stickers.length, stamps.length)})
            </button>
          )}
        </div>
        {stamps.length > 0 && <div className="hint">{stamps.length} stamped with the phone</div>}
        {(detected?.items.length ?? 0) > 0 && (
          <button className="action secondary" style={{ marginTop: "0.4em" }} onClick={() => session.useDetected()}>
            Use the {detected!.items.length} stickers found on the arm
          </button>
        )}
        {detected?.strokes_url && <div className="hint">Marker drawing found: pick “My drawing”.</div>}
      </div>
      <div className="card" style={{ display: "flex", gap: "0.4em", alignItems: "center", flexWrap: "wrap" }}>
        <span className="label" style={{ marginRight: "auto" }}>
          Pressure map <Key k="P" />
        </span>
        <button className={`tab ${comfort && !after ? "on" : ""}`} onClick={() => useStore.setState({ comfort: true, comfortAfter: false })}>
          before
        </button>
        <button className={`tab ${comfort && after ? "on" : ""}`} onClick={() => useStore.setState({ comfort: true, comfortAfter: true })}>
          after relief
        </button>
        {comfort && <button className="tab" onClick={() => useStore.setState({ comfort: false })}>off</button>}
      </div>
      {comfort && <Legend kind="pressure" />}
      {drag.ghost && (
        <div style={{ position: "fixed", left: drag.ghost.x - 36, top: drag.ghost.y - 36, pointerEvents: "none", zIndex: 40, filter: "drop-shadow(0 4px 8px #0008)" }}>
          <StickerIcon design={drag.ghost.d} size={72} />
        </div>
      )}
    </>
  );
}
