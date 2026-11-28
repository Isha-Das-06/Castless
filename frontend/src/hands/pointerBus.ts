// Turns hand gestures into UI actions: a magnetic cursor over buttons, dwell or pinch to click, open
// palm to orbit the camera. The mouse wins whenever it was used in the last second.
import { DwellTracker, type GestureState } from "./gestures";

export const MAGNET_PX = 48;
const MOUSE_WINS_MS = 1000;

let lastMouse = 0;
if (typeof window !== "undefined") {
  window.addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse" && e.isTrusted) lastMouse = performance.now();
  });
}

export function mouseActive(now = performance.now()): boolean {
  return now - lastMouse < MOUSE_WINS_MS;
}

export interface Target {
  id: string;
  el: Element;
  cx: number;
  cy: number;
}

/** Clickable elements (buttons, tabs, [data-dwell]) with their centres. */
export function collectTargets(root: ParentNode = document): Target[] {
  const out: Target[] = [];
  root.querySelectorAll("button:not([disabled]), [data-dwell], a.action").forEach((el, i) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return;
    out.push({ id: (el as HTMLElement).dataset.dwell ?? `t${i}:${el.textContent?.slice(0, 20)}`, el, cx: r.left + r.width / 2, cy: r.top + r.height / 2 });
  });
  return out;
}

/** Nearest target whose box (grown by MAGNET_PX) contains the point. */
export function magnet(x: number, y: number, targets: Target[]): Target | null {
  let best: Target | null = null;
  let bestD = Infinity;
  for (const t of targets) {
    const r = t.el.getBoundingClientRect();
    if (x < r.left - MAGNET_PX || x > r.right + MAGNET_PX || y < r.top - MAGNET_PX || y > r.bottom + MAGNET_PX) continue;
    const d = Math.hypot(x - t.cx, y - t.cy);
    if (d < bestD) {
      bestD = d;
      best = t;
    }
  }
  return best;
}

export interface BusOutput {
  x: number; // px, after magnet
  y: number;
  dwell: number; // 0..1
  target: Target | null;
  clicked: Target | null;
  dragging: string | null; // the sticker being carried, if any
}

/** A pinch over the 3D view (no button there): click the canvas at that point, as a mouse would, so
 * a picked sticker lands on the splint. */
export function clickCanvasAt(x: number, y: number): void {
  const el = document.elementFromPoint(x, y);
  if (el instanceof HTMLCanvasElement) el.dispatchEvent(new MouseEvent("click", { clientX: x, clientY: y, bubbles: true }));
}

export class PointerBus {
  private dwell = new DwellTracker();
  private pressed: Target | null = null;
  private pressedFree = false;
  /** Pinch on a [data-grab] element (a sticker) and keep pinching: it is carried until the release. */
  dragging: string | null = null;

  constructor(
    private onOrbit: (dx: number) => void,
    private onFreeClick: (x: number, y: number) => void = clickCanvasAt,
    private onGrab: (what: string) => void = () => {},
  ) {}

  update(g: GestureState, t: number, w = window.innerWidth, h = window.innerHeight, targets = collectTargets()): BusOutput {
    let x = g.cursor.x * w;
    let y = g.cursor.y * h;
    if (this.dragging) {
      // carrying a sticker: no magnet, no dwell; let go to drop it where the cursor is
      if (g.pinchEnd || !g.present) {
        this.dragging = null;
        this.pressed = null;
        if (g.present && !magnet(x, y, targets)) this.onFreeClick(x, y);
        return { x, y, dwell: 0, target: null, clicked: null, dragging: null };
      }
      return { x, y, dwell: 0, target: null, clicked: null, dragging: this.dragging };
    }
    const tgt = g.present ? magnet(x, y, targets) : null;
    if (tgt) {
      x = tgt.cx;
      y = tgt.cy;
    }
    if (g.palm && g.palmDx) this.onOrbit(g.palmDx);
    let clicked: Target | null = null;
    if (g.pinchStart) {
      const grab = (tgt?.el as HTMLElement | undefined)?.dataset?.grab;
      if (grab) {
        this.dragging = grab;
        this.onGrab(grab);
        return { x, y, dwell: 0, target: tgt, clicked: null, dragging: grab };
      }
      this.pressed = tgt;
      this.pressedFree = !tgt;
    }
    if (g.pinchEnd && this.pressed && tgt && this.pressed.el === tgt.el) clicked = tgt;
    // pinch and release away from any button (the cursor is locked meanwhile): a click on the 3D view
    if (g.pinchEnd && this.pressedFree && !tgt) this.onFreeClick(x, y);
    if (g.pinchEnd) {
      this.pressed = null;
      this.pressedFree = false;
    }
    const d = this.dwell.update(g.present && !g.pinching ? (tgt?.id ?? null) : null, t);
    if (d.fired && tgt && tgt.id === d.fired) clicked = tgt;
    if (clicked) (clicked.el as HTMLElement).click();
    return { x, y, dwell: d.progress, target: tgt, clicked, dragging: null };
  }
}
