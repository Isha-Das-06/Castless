// Webcam hand tracking with MediaPipe Tasks (HandLandmarker). Everything loads from /mediapipe/ on our
// own origin (wasm + model copied at build time): no CDN on stage. Runs at ~30 Hz from a 640x480
// webcam, only while hand tracking is on in the Design step (GPU contention, plan section 12).
import { FilesetResolver, HandLandmarker } from "@mediapipe/tasks-vision";

import type { P3 } from "./gestures";

export const MEDIAPIPE_BASE = "/mediapipe";

export class HandTracker {
  readonly video: HTMLVideoElement;
  private landmarker: HandLandmarker | null = null;
  private stream: MediaStream | null = null;
  private raf = 0;
  private lastT = 0;
  onHand: ((lm: P3[] | null, t: number) => void) | null = null;
  error: string | null = null;

  constructor() {
    this.video = document.createElement("video");
    this.video.muted = true;
    this.video.playsInline = true;
  }

  async start(): Promise<boolean> {
    try {
      const vision = await FilesetResolver.forVisionTasks(`${MEDIAPIPE_BASE}/wasm`);
      this.landmarker = await HandLandmarker.createFromOptions(vision, {
        baseOptions: { modelAssetPath: `${MEDIAPIPE_BASE}/hand_landmarker.task`, delegate: "GPU" },
        runningMode: "VIDEO",
        numHands: 1,
      });
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480, frameRate: { ideal: 30, max: 30 } },
        audio: false,
      });
      this.video.srcObject = this.stream;
      await this.video.play();
      this.loop();
      return true;
    } catch (e) {
      this.error = (e as Error).message ?? String(e);
      this.stop();
      return false;
    }
  }

  private loop = () => {
    this.raf = requestAnimationFrame(this.loop);
    const now = performance.now();
    if (!this.landmarker || this.video.readyState < 2 || now - this.lastT < 1000 / 30) return;
    this.lastT = now;
    const res = this.landmarker.detectForVideo(this.video, now);
    this.onHand?.(res.landmarks?.[0] ?? null, now / 1000);
  };

  stop(): void {
    cancelAnimationFrame(this.raf);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.landmarker?.close();
    this.landmarker = null;
  }
}
