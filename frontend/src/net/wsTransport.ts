import { isServerMsg, type ClientCmd, type ServerMsg } from "./protocol";
import { Emitter, type ConnState, type Transport } from "./transport";

/** WebSocket to the same origin (/ws), reconnecting with backoff. */
export class WsTransport implements Transport {
  readonly kind = "ws" as const;
  private ws: WebSocket | null = null;
  private msgs = new Emitter<ServerMsg>();
  private bins = new Emitter<ArrayBuffer>();
  private states = new Emitter<ConnState>();
  private queue: string[] = [];
  private retry = 0;
  private closed = false;
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor(private url: string = defaultWsUrl()) {}

  connect(): void {
    this.closed = false;
    this.states.emit("connecting");
    const ws = new WebSocket(this.url);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => {
      this.retry = 0;
      this.states.emit("open");
      for (const q of this.queue.splice(0)) ws.send(q);
    };
    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        try {
          const m = JSON.parse(ev.data);
          if (isServerMsg(m)) this.msgs.emit(m);
        } catch (e) {
          console.warn("bad message", e);
        }
      } else {
        this.bins.emit(ev.data as ArrayBuffer);
      }
    };
    ws.onclose = () => {
      this.states.emit("closed");
      this.ws = null;
      if (!this.closed) {
        const wait = Math.min(500 * 2 ** this.retry++, 5000);
        this.timer = setTimeout(() => this.connect(), wait);
      }
    };
    this.ws = ws;
  }

  close(): void {
    this.closed = true;
    if (this.timer) clearTimeout(this.timer);
    this.ws?.close();
  }

  send(cmd: ClientCmd): void {
    const text = JSON.stringify({ v: 1, ...cmd });
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(text);
    else this.queue.push(text);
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
    return url;
  }
}

function defaultWsUrl(): string {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}/ws`;
}
