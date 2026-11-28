import type { ClientCmd, DesignReadyMsg, ServerMsg } from "./protocol";
import { Emitter, type ConnState, type Transport } from "./transport";

/** One line of ws_log.jsonl: a JSON message or a binary point frame stored beside the log. */
export interface LogEntry {
  t: number;
  msg?: ServerMsg;
  bin?: string;
}

export function parseLog(text: string): LogEntry[] {
  const out: LogEntry[] = [];
  for (const line of text.split("\n")) {
    if (!line.trim()) continue;
    try {
      out.push(JSON.parse(line));
    } catch {
      /* skip a torn last line */
    }
  }
  return out;
}

/**
 * Frontend-only replay of a recorded session (panic tier, `X`). Plays the log with its original
 * timing (``speed`` 1) or instantly (``speed`` 0), and answers commands from what was recorded:
 * a slider request gets the newest recorded design.ready with the request's req_id.
 */
export class ReplayTransport implements Transport {
  readonly kind = "replay" as const;
  private msgs = new Emitter<ServerMsg>();
  private bins = new Emitter<ArrayBuffer>();
  private states = new Emitter<ConnState>();
  private entries: LogEntry[] = [];
  private timers: ReturnType<typeof setTimeout>[] = [];
  private loaded: Promise<void> | null = null;

  constructor(
    private base: string,
    private speed = 0,
    private fetcher: (url: string) => Promise<Response> = (u) => fetch(u),
  ) {
    this.base = base.replace(/\/$/, "");
  }

  load(): Promise<void> {
    if (!this.loaded) {
      this.loaded = this.fetcher(`${this.base}/ws_log.jsonl`)
        .then((r) => {
          if (!r.ok) throw new Error(`no demo bundle at ${this.base}`);
          return r.text();
        })
        .then((t) => {
          this.entries = parseLog(t);
        });
    }
    return this.loaded;
  }

  /** Recorded JSON messages in order (after ``load``). */
  messages(): ServerMsg[] {
    return this.entries.flatMap((e) => (e.msg ? [e.msg] : []));
  }

  connect(): void {
    this.states.emit("connecting");
    this.load()
      .then(() => {
        this.states.emit("open");
        this.play(this.entries);
      })
      .catch((e) => {
        console.error(e);
        this.states.emit("closed");
      });
  }

  private play(entries: LogEntry[]): void {
    const t0 = entries.length ? entries[0].t : 0;
    for (const e of entries) {
      const fire = () => {
        if (e.msg) this.msgs.emit(this.rewrite(e.msg));
        else if (e.bin)
          this.fetcher(`${this.base}/${e.bin}`)
            .then((r) => r.arrayBuffer())
            .then((b) => this.bins.emit(b))
            .catch(() => undefined);
      };
      if (this.speed <= 0) fire();
      else this.timers.push(setTimeout(fire, ((e.t - t0) * 1000) / this.speed));
    }
  }

  private rewrite<T extends ServerMsg>(m: T): T {
    return m;
  }

  close(): void {
    for (const t of this.timers) clearTimeout(t);
    this.timers = [];
    this.states.emit("closed");
  }

  send(cmd: ClientCmd): void {
    if (cmd.type === "design.preview") {
      const last = [...this.entries].reverse().find((e) => e.msg?.type === "design.ready")?.msg as
        | DesignReadyMsg
        | undefined;
      if (last) {
        const reply: DesignReadyMsg = { ...last, req_id: cmd.req_id, quality: cmd.quality ?? "draft" };
        setTimeout(() => this.msgs.emit(reply), 60);
      }
    } else if (cmd.type === "scan.start" || cmd.type === "rescan.start") {
      const label = cmd.type === "rescan.start" ? "B" : (cmd.label ?? "A");
      const start = this.entries.findIndex(
        (e) => e.msg?.type === "scan.status" && e.msg.label === label && e.msg.state === "streaming",
      );
      if (start >= 0) {
        const saved = this.speed;
        this.speed = Math.max(saved, 1);
        this.play(this.entries.slice(start));
        this.speed = saved;
      }
    }
  }

  onMessage(cb: (m: ServerMsg) => void) {
    return this.msgs.on(cb);
  }
  onBinary(cb: (b: ArrayBuffer) => void) {
    return this.bins.on(cb);
  }
  onState(cb: (s: ConnState) => void) {
    return this.states.on(cb);
  }
  resolveUrl(url: string): string {
    if (/^https?:/.test(url)) return url;
    // bundle-relative files ("shell.cmesh") or absolute server paths rewritten at bundle time
    return url.startsWith("/") ? url : `${this.base}/${url}`;
  }
}
