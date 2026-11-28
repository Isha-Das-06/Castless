// Session controller: owns the transport, routes messages into the store, schedules design previews,
// and implements the three demo tiers: live/backend-replay (D) over the WebSocket and the
// frontend-only panic replay (X).
import { decodePointFrame, type PointFrame } from "../net/pointFrame";
import type { ClientCmd, DesignParams } from "../net/protocol";
import { ReplayTransport } from "../net/replayTransport";
import { Emitter, type Transport } from "../net/transport";
import { WsTransport } from "../net/wsTransport";
import { activeScan, hasOwnScan, haveArtifacts, useStore } from "../state/store";
import { PreviewScheduler } from "./scheduler";
import { missingArtifacts, type StepId } from "./steps";

export const DEMO_BUNDLE = "/demo/default";

class Session {
  transport: Transport | null = null;
  readonly points = new Emitter<PointFrame>();
  readonly scheduler: PreviewScheduler;
  private unsubs: (() => void)[] = [];
  private filling = false;
  private recording: { t0: number; lines: string[] } | null = null;

  constructor() {
    this.scheduler = new PreviewScheduler(
      (cmd) => this.send(cmd),
      () => activeScan(useStore.getState())?.scanId ?? null,
      // Number this page's requests from the clock, so they are always newer than anything an
      // earlier page (or the server's automatic first splint, which reuses those numbers) sent.
      Date.now(),
    );
    // mirror "updating / building print-quality / idle" into the store for the status badge
    this.scheduler.onChange = () => {
      const busy = this.scheduler.status();
      if (useStore.getState().designBusy !== busy) useStore.setState({ designBusy: busy });
    };
  }

  start(t: Transport = new WsTransport()): void {
    this.use(t);
  }

  use(t: Transport): void {
    for (const u of this.unsubs.splice(0)) u();
    this.transport?.close();
    this.transport = t;
    useStore.setState({ transport: t.kind });
    this.unsubs.push(
      t.onState((s) => useStore.getState().setConn(s)),
      t.onMessage((m) => {
        if (this.recording) {
          this.recording.lines.push(JSON.stringify({ t: (performance.now() - this.recording.t0) / 1000, msg: m }));
        }
        if (m.type === "error") this.scheduler.onError();
        useStore.getState().apply(m, (id) => {
          const ok = this.scheduler.onReady(id);
          if (ok) useStore.setState({ designUpdatedAt: Date.now() });
          return ok;
        });
        // a phone tap on the arm places the armed sticker in the design
        if (m.type === "stamp.event" && t.kind === "ws") {
          this.placeSticker(m.design, m.pos_mm as [number, number, number], m.normal as [number, number, number], "phone");
        }
      }),
      t.onBinary((b) => {
        try {
          this.points.emit(decodePointFrame(b));
        } catch (e) {
          console.warn(e);
        }
      }),
    );
    t.connect();
  }

  resolve(url: string): string {
    return this.transport ? this.transport.resolveUrl(url) : url;
  }

  send(cmd: ClientCmd): void {
    this.transport?.send(cmd);
  }

  // ---------------------------------------------------------------- sliders

  sliderInput(p: Partial<DesignParams>): void {
    const s = useStore.getState();
    s.setParams(p);
    this.scheduler.input(useStore.getState().params);
  }

  /** Discrete design choices (pattern, name, stickers): an immediate draft, no 0.6 mm final. */
  designChange(p: Partial<DesignParams>): void {
    useStore.getState().setParams(p);
    this.scheduler.request("draft", useStore.getState().params);
  }

  sliderRelease(p: Partial<DesignParams> = {}): void {
    const s = useStore.getState();
    s.setParams(p);
    this.scheduler.release(useStore.getState().params);
  }

  /** A sticker tapped onto the splint (screen) or stamped on the arm (phone, via stamp.event). */
  placeSticker(design: string, pos: [number, number, number], normal: [number, number, number],
               source: "screen" | "phone" | "detected" = "screen"): void {
    const s = useStore.getState();
    const id = `st${(s.params.stickers?.length ?? 0) + 1}_${Date.now() % 100000}`;
    const st = { id, design, pos_mm: pos, normal, size_mm: 22, rot_deg: 0, mode: "emboss" as const, source };
    this.send({ type: "sticker.place", id, design, pos_mm: pos, normal, scale: 1.1, rot_deg: 0, source });
    const stickers = [...(s.params.stickers ?? []), st].slice(-12);
    useStore.setState({ placing: null });
    this.designChange({ stickers: stickers as DesignParams["stickers"] });
  }

  /** Stickers found on the arm in the scan colours become embossed stickers. */
  useDetected(): void {
    const s = useStore.getState();
    const items = s.detected?.items ?? [];
    if (!items.length) return;
    const add = items.map((d, i) => ({
      id: `det${i}_${Date.now() % 100000}`,
      design: d.design,
      pos_mm: d.pos_mm,
      normal: d.normal,
      size_mm: 20,
      rot_deg: 0,
      mode: "emboss" as const,
      source: "detected" as const,
    }));
    const stickers = [...(s.params.stickers ?? []), ...add].slice(-12);
    this.designChange({ stickers: stickers as DesignParams["stickers"] });
  }

  /** Shift+S: start / stop recording the incoming stream; stopping downloads ws_log.jsonl. */
  toggleRecording(): boolean {
    if (!this.recording) {
      this.recording = { t0: performance.now(), lines: [] };
      return true;
    }
    const blob = new Blob([this.recording.lines.join("\n") + "\n"], { type: "application/x-ndjson" });
    this.recording = null;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "ws_log.jsonl";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    return false;
  }

  // ---------------------------------------------------------------- demo tiers

  /** D: live capture <-> backend replay of a recording. */
  toggleMode(): void {
    const s = useStore.getState();
    const mode = s.mode === "live" ? "replay" : "live";
    this.send({ type: "session.mode", mode, recording: mode === "replay" ? (s.recordings[0] ?? null) : null });
  }

  /** X: frontend-only canned data. Works with the backend down. */
  panic(): void {
    useStore.getState().reset();
    this.use(new ReplayTransport(DEMO_BUNDLE, 0));
  }

  /** Back from panic to the live WebSocket. */
  reconnect(): void {
    this.use(new WsTransport());
  }

  /** Cold entry: anything a step needs that is missing is filled from the demo bundle. */
  async ensure(step: StepId): Promise<void> {
    const missing = missingArtifacts(step, haveArtifacts(useStore.getState()));
    if (!missing.length || this.filling || this.transport?.kind === "replay") return;
    // Our own scan is on the server: its splint and the rest are on the way, and every step copes
    // with a missing artifact (it offers the action instead). The demo bundle is for a cold start
    // only; filling from it here would replace the user's scan with the canned one.
    if (hasOwnScan(useStore.getState())) return;
    this.filling = true;
    try {
      const fill = new ReplayTransport(DEMO_BUNDLE, 0);
      await fill.load();
      const store = useStore.getState();
      const hadDesign = haveArtifacts(store).design;
      for (const m of fill.messages()) {
        if (m.type === "hello" || m.type === "error") continue;
        if (m.type === "design.ready" && hadDesign && m.quality !== "final") continue;
        useStore.getState().apply(m);
      }
      // demo URLs are relative to the bundle: route them through it
      this.bundleBase = DEMO_BUNDLE;
    } catch (e) {
      console.warn("cold entry: no demo bundle", e);
    } finally {
      this.filling = false;
    }
  }

  bundleBase: string | null = null;

  /** URL for a mesh/file named in a message, honouring a demo bundle used for cold entry. */
  url(u: string | null | undefined): string | null {
    if (!u) return null;
    if (this.transport?.kind === "replay") return this.transport.resolveUrl(u);
    if (this.bundleBase && !u.startsWith("/")) return `${this.bundleBase}/${u}`;
    return u;
  }

  // ---------------------------------------------------------------- main action (Space)

  mainAction(step: StepId): void {
    const s = useStore.getState();
    const a = s.scanA ? s.scans[s.scanA] : null;
    switch (step) {
      case "ready":
        s.setStep("scan");
        this.send({ type: "scan.start", label: "A" });
        break;
      case "scan":
        if (a && a.state === "streaming") this.send({ type: "scan.stop" });
        else this.send({ type: "scan.start", label: "A" });
        break;
      case "splint":
      case "design":
        this.sliderRelease();
        break;
      case "rescan":
        if (!s.compare) this.send({ type: "rescan.start" });
        else useStore.setState({ rescanView: s.rescanView === "old" ? "new" : "old" });
        break;
      case "outputs":
        if (s.finalDesign?.design_id) this.send({ type: "outputs.request", design_id: s.finalDesign.design_id });
        else this.sliderRelease();
        break;
      case "ar":
        if (!s.finalDesign) this.sliderRelease();
        break;
      case "timeline":
        engineMorph(s.morphT > 0.5 ? 0 : 1);
        break;
      default:
        break;
    }
  }
}

export const session = new Session();

/** Timeline Space: animate the morph between scan A and scan B. */
let morphHook: ((t: number) => void) | null = null;
export function setMorphHook(fn: (t: number) => void): void {
  morphHook = fn;
}
function engineMorph(t: number): void {
  useStore.setState({ morphT: t });
  morphHook?.(t);
}
