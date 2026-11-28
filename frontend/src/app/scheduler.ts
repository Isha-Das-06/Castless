// Slider -> design.preview scheduling (plan section 5.4):
// * trailing 120 ms debounce, ``draft`` while dragging, ``final`` on release;
// * at most one request in flight plus one queued (the newest replaces the queued one);
// * design.ready older than the newest request *sent* is dropped.
import type { DesignParams, DesignPreviewCmd } from "../net/protocol";

export const DEBOUNCE_MS = 120;
export const INFLIGHT_TIMEOUT_MS = 8000;
export const FINAL_TIMEOUT_MS = 90000; // a print-quality build takes ~10-15 s; give up showing it after this

/** What the user is waiting for: nothing, a quick preview, or the print-quality (final) build. */
export type DesignBusy = "idle" | "draft" | "final";

type Timer = ReturnType<typeof setTimeout>;

export class PreviewScheduler {
  latest = 0; // last req_id created
  lastSent = 0; // last req_id actually sent
  inflight: number | null = null;
  queued: DesignPreviewCmd | null = null;
  finalPending: number | null = null; // req_id of a final build not answered yet
  lastDraftSent = -1; // req_id of the newest draft sent
  shown = -1; // req_id of the newest reply shown
  onChange: (() => void) | null = null;
  private debounce: Timer | null = null;
  private watchdog: Timer | null = null;
  private finalWatchdog: Timer | null = null;

  status(): DesignBusy {
    if (this.debounce || this.queued || (this.inflight !== null && this.inflight !== this.finalPending)) return "draft";
    return this.finalPending !== null ? "final" : "idle";
  }

  private notify(): void {
    this.onChange?.();
  }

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
    this.notify();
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
    if (quality === "final") {
      this.finalPending = cmd.req_id;
      if (this.finalWatchdog) clearTimeout(this.finalWatchdog);
      this.finalWatchdog = setTimeout(() => {
        this.finalPending = null;
        this.notify();
      }, FINAL_TIMEOUT_MS);
    } else {
      this.finalPending = null; // a newer change supersedes the final build being made
    }
    if (this.inflight !== null && quality === "draft") {
      this.queued = cmd; // newest replaces the queued one
      this.notify();
      return cmd.req_id;
    }
    this.queued = null;
    this.dispatch(cmd);
    this.notify();
    return cmd.req_id;
  }

  private dispatch(cmd: DesignPreviewCmd): void {
    this.inflight = cmd.req_id;
    this.lastSent = cmd.req_id;
    if (cmd.quality === "draft") this.lastDraftSent = cmd.req_id;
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
    this.notify();
  }

  /** A design.ready arrived. Returns true if the UI should show it. */
  onReady(reqId: number): boolean {
    // Show a reply unless a newer *draft* was sent after it, or something newer is already shown.
    // A final (print-quality) build does not hide the quick preview sent just before it: the
    // preview shows within a second and the final replaces it when ready.
    const accept = reqId >= this.lastDraftSent && reqId >= this.shown;
    if (accept) this.shown = reqId;
    if (this.finalPending !== null && reqId >= this.finalPending) {
      this.finalPending = null;
      if (this.finalWatchdog) clearTimeout(this.finalWatchdog);
    }
    if (this.inflight !== null && reqId >= this.inflight) {
      if (this.watchdog) clearTimeout(this.watchdog);
      this.settle();
    }
    this.notify();
    return accept;
  }

  /** The server sent an error: free the slot so the queue keeps moving. */
  onError(): void {
    this.finalPending = null;
    if (this.inflight !== null) this.settle();
    this.notify();
  }

  dispose(): void {
    if (this.debounce) clearTimeout(this.debounce);
    if (this.watchdog) clearTimeout(this.watchdog);
    if (this.finalWatchdog) clearTimeout(this.finalWatchdog);
  }
}
