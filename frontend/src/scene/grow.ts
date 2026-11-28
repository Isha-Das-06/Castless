import gsap from "gsap";
import * as THREE from "three";

import type { HeatUniforms } from "./heatmapMaterial";

/**
 * "Splint grows": reveal from the elbow (+z) to the fingers (-z), then settle onto the arm.
 * The frontend owns the pacing (decision 1.5): minimum beat durations so a fast backend still
 * looks deliberate.
 */
export const MIN_GROW_S = 1.6;
export const SETTLE_S = 0.5;

export function playGrow(u: HeatUniforms, zMin: number, zMax: number, onDone?: () => void): gsap.core.Timeline {
  u.uGrowOn.value = 1;
  u.uGrow.value = zMax + 2;
  u.uSettle.value = 0;
  const tl = gsap.timeline({
    onComplete: () => {
      u.uGrowOn.value = 0;
      onDone?.();
    },
  });
  tl.to(u.uGrow, { value: zMin - 8, duration: MIN_GROW_S, ease: "power1.inOut" });
  tl.to(u.uSettle, { value: 1, duration: SETTLE_S, ease: "back.out(1.6)" }, `-=${SETTLE_S * 0.4}`);
  return tl;
}

/**
 * "Print" reveal for a new print-quality splint: a glowing layer line rises from the table (-y) to
 * the top of the shell, like the printer building it, while the old splint fades to a ghost.
 */
export const PRINT_S = 1.6;
const PRINT_GLOW = new THREE.Color("#7EC8FF");

export function playPrint(u: HeatUniforms, yMin: number, yMax: number, onDone?: () => void): gsap.core.Timeline {
  const band = u.uBand.value.clone();
  u.uPrint.value = 1;
  u.uGrowOn.value = 1;
  u.uSettle.value = 1;
  u.uBand.value.copy(PRINT_GLOW);
  u.uGrow.value = yMin - 1;
  const tl = gsap.timeline({
    onComplete: () => {
      u.uGrowOn.value = 0;
      u.uPrint.value = 0;
      u.uBand.value.copy(band);
      onDone?.();
    },
  });
  tl.to(u.uGrow, { value: yMax + 1.5, duration: PRINT_S, ease: "power1.inOut" });
  return tl;
}

export function crossfade(from: { opacity: number } | null, to: { opacity: number }, ms = 300): gsap.core.Timeline {
  const tl = gsap.timeline();
  to.opacity = 0;
  tl.to(to, { opacity: 1, duration: ms / 1000, ease: "power1.out" }, 0);
  if (from) tl.to(from, { opacity: 0, duration: ms / 1000, ease: "power1.in" }, 0);
  return tl;
}
