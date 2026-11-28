// Hand gestures from MediaPipe hand landmarks (21 points, normalised image coords). Pure logic, no DOM.
// Plan section 8:
//  * cursor: mirrored index tip, only the central 60 % of the frame maps to the full screen, One Euro.
//  * pinch: distance(4, 8) / distance(0, 9); on below 0.25, off above 0.40, held 2 frames; the cursor
//    locks while pinching.
//  * dwell: 1.0 s ring, 150 ms grace when the target is lost briefly, 800 ms cooldown after a selection.
//  * open palm held 300 ms rotates the arm.
import { OneEuro2D } from "./oneEuro";

export interface P3 {
  x: number;
  y: number;
  z?: number;
}

export const PINCH_ON = 0.25;
export const PINCH_OFF = 0.4;
export const PINCH_FRAMES = 2;
export const ACTIVE_FRACTION = 0.6;
export const DWELL_S = 1.0;
export const GRACE_S = 0.15;
export const COOLDOWN_S = 0.8;
export const PALM_HOLD_S = 0.3;

const dist = (a: P3, b: P3) => Math.hypot(a.x - b.x, a.y - b.y);
const clamp01 = (v: number) => Math.min(Math.max(v, 0), 1);

/** Mirrored index tip; the central ``active`` fraction of the camera frame spans the whole screen. */
export function cursorFromTip(tip: P3, active = ACTIVE_FRACTION): { x: number; y: number } {
  const m = (1 - active) / 2;
  return { x: clamp01((1 - tip.x - m) / active), y: clamp01((tip.y - m) / active) };
}

export function pinchRatio(lm: P3[]): number {
  return dist(lm[4], lm[8]) / Math.max(dist(lm[0], lm[9]), 1e-6);
}

/** All four fingers extended (tip farther from the wrist than its PIP joint) and the thumb spread. */
export function isOpenPalm(lm: P3[]): boolean {
  const w = lm[0];
  const fingers: [number, number][] = [
    [8, 6],
    [12, 10],
    [16, 14],
    [20, 18],
  ];
  const ext = fingers.every(([tip, pip]) => dist(lm[tip], w) > dist(lm[pip], w) * 1.15);
  const thumb = dist(lm[4], lm[5]) / Math.max(dist(lm[0], lm[9]), 1e-6) > 0.45;
  return ext && thumb;
}

export interface GestureState {
  present: boolean;
  cursor: { x: number; y: number };
  pinching: boolean;
  pinchStart: boolean;
  pinchEnd: boolean;
  palm: boolean; // open palm held long enough
  palmDx: number; // horizontal hand motion while the palm is held (screen fraction)
}

export class GestureEngine {
  private filter = new OneEuro2D(1.0, 0.02);
  private pinching = false;
  private onCount = 0;
  private offCount = 0;
  private locked: { x: number; y: number } | null = null;
  private palmSince: number | null = null;
  private lastPalmX: number | null = null;
  private cursor = { x: 0.5, y: 0.5 };
  /** While dragging something (a sticker), the cursor follows the hand during the pinch instead of locking. */
  follow = false;

  update(lm: P3[] | null, t: number): GestureState {
    const none: GestureState = {
      present: false,
      cursor: this.cursor,
      pinching: false,
      pinchStart: false,
      pinchEnd: this.pinching,
      palm: false,
      palmDx: 0,
    };
    if (!lm || lm.length < 21) {
      this.filter.reset();
      this.pinching = false;
      this.locked = null;
      this.palmSince = null;
      this.lastPalmX = null;
      this.onCount = this.offCount = 0;
      return none;
    }
    const raw = cursorFromTip(lm[8]);
    const smooth = this.filter.filter(raw, t);
    const r = pinchRatio(lm);
    let pinchStart = false;
    let pinchEnd = false;
    if (!this.pinching) {
      this.onCount = r < PINCH_ON ? this.onCount + 1 : 0;
      if (this.onCount >= PINCH_FRAMES) {
        this.pinching = true;
        pinchStart = true;
        this.offCount = 0;
        this.locked = { ...this.cursor };
      }
    } else {
      this.offCount = r > PINCH_OFF ? this.offCount + 1 : 0;
      if (this.offCount >= PINCH_FRAMES) {
        this.pinching = false;
        pinchEnd = true;
        this.onCount = 0;
        this.locked = null;
      }
    }
    this.cursor = this.follow ? smooth : (this.locked ?? smooth);
    const open = !this.pinching && isOpenPalm(lm);
    if (open) this.palmSince ??= t;
    else this.palmSince = null;
    const palm = this.palmSince !== null && t - this.palmSince >= PALM_HOLD_S;
    let palmDx = 0;
    if (palm) {
      if (this.lastPalmX !== null) palmDx = smooth.x - this.lastPalmX;
      this.lastPalmX = smooth.x;
    } else this.lastPalmX = null;
    return { present: true, cursor: this.cursor, pinching: this.pinching, pinchStart, pinchEnd, palm, palmDx };
  }
}

/** Dwell-to-select over targets. ``update`` returns the ring progress and, once, the fired target. */
export class DwellTracker {
  private target: string | null = null;
  private since = 0;
  private lostAt: number | null = null;
  private cooldownUntil = -Infinity;

  update(target: string | null, t: number): { target: string | null; progress: number; fired: string | null } {
    if (t < this.cooldownUntil) {
      this.target = null;
      return { target: null, progress: 0, fired: null };
    }
    if (target === null) {
      if (this.target !== null) {
        this.lostAt ??= t;
        if (t - this.lostAt > GRACE_S) {
          this.target = null;
          this.lostAt = null;
        }
      }
    } else if (target !== this.target) {
      this.target = target;
      this.since = t;
      this.lostAt = null;
    } else {
      this.lostAt = null;
    }
    if (this.target === null) return { target: null, progress: 0, fired: null };
    const progress = Math.min((t - this.since) / DWELL_S, 1);
    if (progress >= 1 && this.lostAt === null) {
      const fired = this.target;
      this.target = null;
      this.cooldownUntil = t + COOLDOWN_S;
      return { target: fired, progress: 1, fired };
    }
    return { target: this.target, progress, fired: null };
  }
}
