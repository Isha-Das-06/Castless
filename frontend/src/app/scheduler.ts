// Slider -> design.preview scheduling (plan section 5.4):
// * trailing 120 ms debounce, ``draft`` while dragging, ``final`` on release;
// * at most one request in flight plus one queued (the newest replaces the queued one);
// * design.ready older than the newest request *sent* is dropped.
import type { DesignParams, DesignPreviewCmd } from "../net/protocol";

export const DEBOUNCE_MS = 120;
export const INFLIGHT_TIMEOUT_MS = 8000;

type Timer = ReturnType<typeof setTimeout>;

export class PreviewScheduler {
  latest = 0; // last req_id created
  lastSent = 0; // last req_id actually sent
  inflight: number | null = null;
  queued: DesignPreviewCmd | null = null;
  private debounce: Timer | null = null;
  private watchdog: Timer | null = null;

  constructor(
    private send: (cmd: DesignPreviewCmd) => void,
    private scanId: () => string | null,
    startReq = 0,
  ) {
    this.latest = startReq;
    this.lastSent = startReq;
  }

  /** Slider moved. */
  input(params: DesignParams): void {
    if (this.debounce) clearTimeout(this.debounce);
    this.debounce = setTimeout(() => {
      this.debounce = null;
      this.request("draft", params);
    }, DEBOUNCE_MS);
  }

  /** Slider released. */
  release(params: DesignParams): void {
    if (this.debounce) clearTimeout(this.debounce);
    this.debounce = null;
    this.request("final", params);
  }

  request(quality: "draft" | "final", params: DesignParams): number | null {
    const scan = this.scanId();
    if (!scan) return null;
    const cmd: DesignPreviewCmd = { type: "design.preview", req_id: ++this.latest, scan_id: scan, quality, params };
    if (this.inflight !== null && quality === "draft") {
      this.queued = cmd; // newest replaces the queued one
      return cmd.req_id;
    }
    this.queued = null;
    this.dispatch(cmd);
    return cmd.req_id;
  }

  private dispatch(cmd: DesignPreviewCmd): void {
    this.inflight = cmd.req_id;
    this.lastSent = cmd.req_id;
    if (this.watchdog) clearTimeout(this.watchdog);
    this.watchdog = setTimeout(() => this.settle(), INFLIGHT_TIMEOUT_MS);
    this.send(cmd);
  }

  private settle(): void {
    this.inflight = null;
    if (this.queued) {
      const q = this.queued;
      this.queued = null;
      this.dispatch(q);
    }
  }

  /** A design.ready arrived. Returns true if the UI should show it. */
  onReady(reqId: number): boolean {
    const accept = reqId >= this.lastSent; // judged before the queued request goes out
    if (this.inflight !== null && reqId >= this.inflight) {
      if (this.watchdog) clearTimeout(this.watchdog);
      this.settle();
    }
    return accept;
  }

  /** The server sent an error: free the slot so the queue keeps moving. */
  onError(): void {
    if (this.inflight !== null) this.settle();
  }

  dispose(): void {
    if (this.debounce) clearTimeout(this.debounce);
    if (this.watchdog) clearTimeout(this.watchdog);
  }
}
