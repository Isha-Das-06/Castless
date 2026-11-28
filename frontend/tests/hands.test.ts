// Gesture logic on synthetic MediaPipe landmark sequences (no camera needed).
import { describe, expect, it } from "vitest";

import {
  COOLDOWN_S,
  cursorFromTip,
  DwellTracker,
  GestureEngine,
  isOpenPalm,
  pinchRatio,
  type P3,
} from "../src/hands/gestures";
import { OneEuro } from "../src/hands/oneEuro";

/** A right hand in image coords (y down), palm facing the camera. ``curl`` 0 = open, 1 = fist. */
function hand(opts: { x?: number; y?: number; pinch?: number; curl?: number } = {}): P3[] {
  const { x = 0.5, y = 0.6, pinch = 1, curl = 0 } = opts;
  const s = 0.15;
  const lm: P3[] = Array.from({ length: 21 }, () => ({ x, y }));
  lm[0] = { x, y: y + s };
  const fingers = [
    [5, 6, 7, 8, -0.35],
    [9, 10, 11, 12, -0.12],
    [13, 14, 15, 16, 0.12],
    [17, 18, 19, 20, 0.35],
  ];
  for (const [mcp, pip, dip, tip, dx] of fingers) {
    lm[mcp] = { x: x + dx * s, y };
    lm[pip] = { x: x + dx * s, y: y - 0.35 * s };
    const ext = 1 - curl;
    lm[dip] = { x: x + dx * s, y: y - (0.35 + 0.25 * ext) * s + curl * 0.2 * s };
    lm[tip] = { x: x + dx * s, y: y - (0.35 + 0.5 * ext) * s + curl * 0.4 * s };
  }
  // thumb: spread out to the side, or brought onto the index tip when pinching
  lm[1] = { x: x - 0.45 * s, y: y + 0.7 * s };
  lm[2] = { x: x - 0.7 * s, y: y + 0.4 * s };
  lm[3] = { x: x - 0.85 * s, y: y + 0.15 * s };
  const spread = { x: x - 1.0 * s, y: y - 0.05 * s };
  const onIndex = { x: lm[8].x + 0.01, y: lm[8].y + 0.01 };
  lm[4] = { x: onIndex.x + (spread.x - onIndex.x) * pinch, y: onIndex.y + (spread.y - onIndex.y) * pinch };
  return lm;
}

describe("cursor mapping", () => {
  it("mirrors and maps the central 60 % to the whole screen", () => {
    expect(cursorFromTip({ x: 0.5, y: 0.5 })).toEqual({ x: 0.5, y: 0.5 });
    expect(cursorFromTip({ x: 0.8, y: 0.2 })).toEqual({ x: 0, y: 0 }); // right of the camera -> left of the screen
    expect(cursorFromTip({ x: 0.2, y: 0.8 })).toEqual({ x: 1, y: 1 });
    expect(cursorFromTip({ x: 0.95, y: 0.05 })).toEqual({ x: 0, y: 0 }); // clamped
  });
});

describe("pinch", () => {
  it("ratio is small when the thumb is on the index tip", () => {
    expect(pinchRatio(hand({ pinch: 0 }))).toBeLessThan(0.25);
    expect(pinchRatio(hand({ pinch: 1 }))).toBeGreaterThan(0.4);
  });

  it("needs 2 frames to turn on and off (hysteresis) and locks the cursor", () => {
    const g = new GestureEngine();
    let t = 0;
    const step = (lm: P3[]) => g.update(lm, (t += 1 / 30));
    for (let i = 0; i < 10; i++) step(hand({ x: 0.5 }));
    expect(step(hand({ pinch: 0 })).pinching).toBe(false); // 1 frame is not enough
    const on = step(hand({ pinch: 0 }));
    expect(on.pinching && on.pinchStart).toBe(true);
    const locked = on.cursor;
    const moved = step(hand({ pinch: 0, x: 0.3 }));
    expect(moved.cursor).toEqual(locked); // cursor locked while pinching
    expect(pinchRatio(hand({ pinch: 0.3 }))).toBeGreaterThan(0.25);
    expect(step(hand({ pinch: 0.3 })).pinching).toBe(true); // between thresholds (ratio ~0.31): stays on
    step(hand({ pinch: 1 }));
    const off = step(hand({ pinch: 1 }));
    expect(off.pinchEnd && !off.pinching).toBe(true);
  });
});

describe("open palm", () => {
  it("detects an open hand and not a fist", () => {
    expect(isOpenPalm(hand())).toBe(true);
    expect(isOpenPalm(hand({ curl: 1 }))).toBe(false);
  });

  it("must be held 300 ms, then reports horizontal motion", () => {
    const g = new GestureEngine();
    let t = 0;
    let last = g.update(hand(), t);
    for (let i = 0; i < 8; i++) last = g.update(hand(), (t += 1 / 30)); // 0.27 s
    expect(last.palm).toBe(false);
    last = g.update(hand(), (t += 0.05));
    expect(last.palm).toBe(true);
    let moved = 0;
    for (let i = 0; i < 10; i++) moved += g.update(hand({ x: 0.5 - 0.02 * (i + 1) }), (t += 1 / 30)).palmDx;
    expect(moved).toBeGreaterThan(0); // hand moves left in the image -> right on the mirrored screen
  });
});

describe("dwell", () => {
  it("fires after 1 s, survives a 150 ms dropout, then cools down 800 ms", () => {
    const d = new DwellTracker();
    expect(d.update("a", 0).progress).toBe(0);
    expect(d.update("a", 0.5).progress).toBeCloseTo(0.5);
    expect(d.update(null, 0.6).target).toBe("a"); // grace
    expect(d.update("a", 0.7).progress).toBeCloseTo(0.7);
    const f = d.update("a", 1.01);
    expect(f.fired).toBe("a");
    expect(d.update("a", 1.2).progress).toBe(0); // cooldown
    expect(d.update("a", 1.01 + COOLDOWN_S + 0.01).progress).toBe(0); // restarts after cooldown
    expect(d.update("a", 1.01 + COOLDOWN_S + 1.02).fired).toBe("a");
  });

  it("loses the target after the grace period", () => {
    const d = new DwellTracker();
    d.update("a", 0);
    d.update(null, 0.1);
    expect(d.update(null, 0.3).target).toBeNull();
    expect(d.update("a", 0.4).progress).toBe(0);
  });
});

describe("One Euro", () => {
  it("cuts jitter on a still hand", () => {
    const f = new OneEuro(1.0, 0.02);
    let seed = 1;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 0.02;
    const raw: number[] = [];
    const out: number[] = [];
    for (let i = 0; i < 120; i++) {
      const v = 0.5 + rnd();
      raw.push(v);
      out.push(f.filter(v, i / 30));
    }
    const sd = (a: number[]) => {
      const m = a.reduce((s, x) => s + x, 0) / a.length;
      return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / a.length);
    };
    expect(sd(out.slice(30))).toBeLessThan(sd(raw.slice(30)) * 0.5);
  });
});

describe("pinch over the 3D view", () => {
  it("clicks the canvas at the cursor when no button is under it", async () => {
    const { PointerBus } = await import("../src/hands/pointerBus");
    const clicks: [number, number][] = [];
    const bus = new PointerBus(() => {}, (x, y) => clicks.push([x, y]));
    const g = (o: object) => ({ present: true, cursor: { x: 0.5, y: 0.5 }, pinching: false, pinchStart: false, pinchEnd: false, palm: false, palmDx: 0, ...o });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const run = (o: object) => bus.update(g(o) as any, 0, 1000, 800, []);
    run({ pinching: true, pinchStart: true });
    expect(clicks).toEqual([]);
    run({ pinching: false, pinchEnd: true });
    expect(clicks).toEqual([[500, 400]]);
    run({}); // no pinch: nothing more
    expect(clicks.length).toBe(1);
  });
});

describe("grab a sticker with a pinch", () => {
  it("carries it while pinching and drops it on the 3D view at the release point", async () => {
    const { PointerBus } = await import("../src/hands/pointerBus");
    const drops: [number, number][] = [];
    const grabbed: string[] = [];
    const bus = new PointerBus(() => {}, (x, y) => drops.push([x, y]), (w) => grabbed.push(w));
    const el = { dataset: { grab: "heart" }, getBoundingClientRect: () => ({ left: 900, right: 960, top: 100, bottom: 160, width: 60, height: 60 }) };
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const targets = [{ id: "heart", el: el as any, cx: 930, cy: 130 }];
    const g = (x: number, y: number, o: object = {}) => ({ present: true, cursor: { x: x / 1000, y: y / 800 }, pinching: false, pinchStart: false, pinchEnd: false, palm: false, palmDx: 0, ...o });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const run = (x: number, y: number, o: object = {}) => bus.update(g(x, y, o) as any, 0, 1000, 800, targets);
    expect(run(925, 128, { pinching: true, pinchStart: true }).dragging).toBe("heart");
    expect(grabbed).toEqual(["heart"]);
    const mid = run(500, 400, { pinching: true }); // carried across, no magnet back to the tray
    expect([mid.x, mid.y, mid.dragging]).toEqual([500, 400, "heart"]);
    expect(run(300, 420, { pinchEnd: true }).dragging).toBeNull();
    expect(drops).toEqual([[300, 420]]);
  });
});
