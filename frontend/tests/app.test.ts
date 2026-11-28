import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { mapKey } from "../src/app/keyboard";
import { DEBOUNCE_MS, PreviewScheduler } from "../src/app/scheduler";
import { missingArtifacts, nextStep, STEPS } from "../src/app/steps";
import { DEFAULT_PARAMS, type DesignPreviewCmd, type ServerMsg } from "../src/net/protocol";
import { parseLog, ReplayTransport } from "../src/net/replayTransport";
import { hasOwnScan, useStore } from "../src/state/store";

describe("preview scheduler", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const make = () => {
    const sent: DesignPreviewCmd[] = [];
    const s = new PreviewScheduler((c) => sent.push(c), () => "scanA");
    return { s, sent };
  };

  it("reports updating, then building print-quality, then idle", () => {
    const { s } = make();
    const seen: string[] = [];
    s.onChange = () => seen.push(s.status());
    s.input(DEFAULT_PARAMS);
    expect(s.status()).toBe("draft"); // waiting out the debounce
    vi.advanceTimersByTime(DEBOUNCE_MS);
    expect(s.status()).toBe("draft"); // preview in flight
    s.release(DEFAULT_PARAMS);
    s.onReady(1); // the preview arrives; the final is still queued behind it
    expect(s.status()).toBe("final");
    s.onReady(2); // print-quality arrives
    expect(s.status()).toBe("idle");
    expect(seen.at(-1)).toBe("idle");
  });

  it("debounces drags by 120 ms (trailing)", () => {
    const { s, sent } = make();
    for (let i = 0; i < 5; i++) {
      s.input({ ...DEFAULT_PARAMS, thickness_mm: 2 + i * 0.1 });
      vi.advanceTimersByTime(50);
    }
    expect(sent).toHaveLength(0);
    vi.advanceTimersByTime(DEBOUNCE_MS);
    expect(sent).toHaveLength(1);
    expect(sent[0].quality).toBe("draft");
    expect(sent[0].params.thickness_mm).toBeCloseTo(2.4);
  });

  it("keeps one in flight plus one queued, newest wins", () => {
    const { s, sent } = make();
    s.request("draft", DEFAULT_PARAMS); // req 1 in flight
    s.request("draft", DEFAULT_PARAMS); // req 2 queued
    s.request("draft", DEFAULT_PARAMS); // req 3 replaces 2
    expect(sent.map((c) => c.req_id)).toEqual([1]);
    expect(s.onReady(1)).toBe(true); // shown, then 3 goes out
    expect(sent.map((c) => c.req_id)).toEqual([1, 3]);
    expect(s.onReady(2)).toBe(false); // stale
    expect(s.onReady(3)).toBe(true);
  });

  it("drops results older than the latest sent and sends final immediately", () => {
    const { s, sent } = make();
    s.request("draft", DEFAULT_PARAMS);
    s.release(DEFAULT_PARAMS); // final bypasses the queue
    expect(sent.map((c) => [c.req_id, c.quality])).toEqual([
      [1, "draft"],
      [2, "final"],
    ]);
    expect(s.onReady(1)).toBe(true); // the quick preview still shows while the final builds
    expect(s.onReady(2)).toBe(true);
    expect(s.onReady(1)).toBe(false); // a late preview never replaces the final
  });

  it("drops a preview superseded by a newer preview", () => {
    const { s } = make();
    s.request("draft", DEFAULT_PARAMS); // 1 in flight
    s.request("draft", DEFAULT_PARAMS); // 2 queued
    s.onReady(1); // frees the slot: 2 goes out
    expect(s.onReady(1)).toBe(false);
    expect(s.onReady(2)).toBe(true);
  });

  it("frees the slot after an error or timeout", () => {
    const { s, sent } = make();
    s.request("draft", DEFAULT_PARAMS);
    s.request("draft", DEFAULT_PARAMS);
    s.onError();
    expect(sent.map((c) => c.req_id)).toEqual([1, 2]);
    s.request("draft", DEFAULT_PARAMS);
    vi.advanceTimersByTime(9000);
    expect(sent.map((c) => c.req_id)).toEqual([1, 2, 3]);
  });
});

describe("steps and keys", () => {
  it("has the nine steps in order with number keys", () => {
    expect(STEPS.map((s) => s.key).join("")).toBe("123456789");
    expect(nextStep("ready", -1)).toBe("ready");
    expect(nextStep("outputs", 1)).toBe("outputs");
    expect(nextStep("scan", 1)).toBe("splint");
  });

  it("declares cold-entry requirements", () => {
    expect(missingArtifacts("splint", {})).toEqual(["skin", "landmarks", "design"]);
    expect(missingArtifacts("splint", { skin: true, landmarks: true, design: true })).toEqual([]);
    expect(missingArtifacts("ready", {})).toEqual([]);
  });

  it("maps presenter keys", () => {
    const k = (key: string, shiftKey = false, now = 0) => mapKey({ key, shiftKey }, "scan", now);
    expect(k("4")).toEqual({ kind: "step", to: "fit" });
    expect(k("PageDown")).toEqual({ kind: "step", to: "splint" });
    expect(k("ArrowLeft")).toEqual({ kind: "step", to: "ready" });
    expect(k(" ")).toEqual({ kind: "main" });
    expect(k("x")).toEqual({ kind: "panic" });
    expect(k("f")).toEqual({ kind: "toggle", what: "heatmap" });
    expect(k("S", true)).toEqual({ kind: "record" });
    expect(k("r", false, 10_000)).toBeNull();
    expect(k("r", false, 10_500)).toEqual({ kind: "reset" }); // R R within 1 s
  });
});

describe("store", () => {
  beforeEach(() => useStore.getState().reset());

  const msg = (m: Record<string, unknown>) => ({ v: 1, sid: "s1", seq: 1, ...m }) as unknown as ServerMsg;

  it("tracks a scan through to its landmarks and lights the ticker", () => {
    const st = useStore.getState();
    st.apply(msg({ type: "scan.status", scan_id: "a", label: "A", state: "streaming", fps: 10, frames: 5 }));
    st.apply(msg({ type: "pipeline.step", job_id: "j", step: "fuse", state: "start" }));
    expect(useStore.getState().ticker.Fuse).toBe("active");
    st.apply(msg({ type: "scan.done", scan_id: "a", skin_url: "/s.cmesh", wrist_circ_mm: 160 }));
    st.apply(msg({ type: "pipeline.step", job_id: "j", step: "validate", state: "done" }));
    const s = useStore.getState();
    expect(s.scanA).toBe("a");
    expect(s.scans.a.skinUrl).toBe("/s.cmesh");
    expect(s.ticker.Check).toBe("done");
    expect(s.ticker.Scan).toBe("done");
  });

  it("drops stale design.ready via the scheduler predicate", () => {
    const st = useStore.getState();
    const ready = (req: number) =>
      msg({
        type: "design.ready",
        req_id: req,
        quality: "draft",
        mesh_url: `/m${req}`,
        validation: { watertight: true, manifold: true, min_wall_mm: 2.4, pass: true },
        metrics: { volume_cm3: 1, grams: 1, min_wall_mm: 2.4 },
      });
    st.apply(ready(5), (id) => id >= 5);
    st.apply(ready(4), (id) => id >= 5);
    expect(useStore.getState().design?.req_id).toBe(5);
  });
});

describe("replay transport", () => {
  const log = [
    { t: 0, msg: { v: 1, sid: "s", seq: 1, type: "hello", mode: "replay", recordings: [] } },
    { t: 0.1, msg: { v: 1, sid: "s", seq: 2, type: "scan.status", scan_id: "a", label: "A", state: "streaming" } },
    { t: 0.2, bin: "ws_bin/000003.bin" },
    {
      t: 0.3,
      msg: {
        v: 1,
        sid: "s",
        seq: 4,
        type: "design.ready",
        req_id: 0,
        quality: "draft",
        mesh_url: "shell_0.cmesh",
        validation: { watertight: true, manifold: true, min_wall_mm: 2.4, pass: true },
        metrics: { volume_cm3: 1, grams: 1, min_wall_mm: 2.4 },
      },
    },
  ]
    .map((e) => JSON.stringify(e))
    .join("\n");

  const fetcher = async (url: string) =>
    url.endsWith("ws_log.jsonl") ? new Response(log + "\n{torn") : new Response(new ArrayBuffer(24));

  it("parses logs and tolerates a torn last line", () => {
    expect(parseLog(log + "\n{torn")).toHaveLength(4);
  });

  it("replays instantly and answers slider requests from the recording", async () => {
    const t = new ReplayTransport("/demo/x/", 0, fetcher);
    const got: ServerMsg[] = [];
    t.onMessage((m) => got.push(m));
    await t.load();
    expect(t.messages().map((m) => m.type)).toEqual(["hello", "scan.status", "design.ready"]);
    t.connect();
    await new Promise((r) => setTimeout(r, 0));
    expect(got.map((m) => m.type)).toEqual(["hello", "scan.status", "design.ready"]);
    t.send({ type: "design.preview", req_id: 9, scan_id: "a", quality: "draft", params: DEFAULT_PARAMS });
    await new Promise((r) => setTimeout(r, 80));
    const last = got[got.length - 1];
    expect(last.type === "design.ready" && last.req_id).toBe(9);
    expect(t.resolveUrl("shell_0.cmesh")).toBe("/demo/x/shell_0.cmesh");
    expect(t.resolveUrl("/api/x")).toBe("/api/x");
  });
});

describe("ar qr", () => {
  it("escapes wifi payload specials", async () => {
    const { wifiPayload } = await import("../src/steps/ArStep");
    expect(wifiPayload("Cast;less", 'p:a"ss', "WPA")).toBe(String.raw`WIFI:T:WPA;S:Cast\;less;P:p\:a\"ss;;`);
  });
});

describe("cold entry", () => {
  it("never replaces the user's own scan with the demo bundle", () => {
    const base = useStore.getState();
    const scan = (state: string) => ({ ...base, transport: "ws" as const, scanA: "mine",
      scans: { mine: { state } } as unknown as typeof base.scans });
    expect(hasOwnScan(scan("processing"))).toBe(true); // splint not arrived yet: wait, do not fill
    expect(hasOwnScan(scan("ready"))).toBe(true);
    expect(hasOwnScan(scan("error"))).toBe(false);
    expect(hasOwnScan({ ...base, transport: "ws", scanA: null })).toBe(false); // true cold start
    expect(hasOwnScan({ ...scan("ready"), transport: "replay" })).toBe(false);
  });
});
