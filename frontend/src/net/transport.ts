// Live (WebSocket) and replay (recorded ws_log.jsonl) transports look the same to the UI.
import type { ClientCmd, ServerMsg } from "./protocol";

export type ConnState = "connecting" | "open" | "closed";

export interface Transport {
  readonly kind: "ws" | "replay";
  connect(): void;
  close(): void;
  send(cmd: ClientCmd): void;
  onMessage(cb: (msg: ServerMsg) => void): () => void;
  onBinary(cb: (buf: ArrayBuffer) => void): () => void;
  onState(cb: (s: ConnState) => void): () => void;
  /** Resolve a URL from a message (replay bundles serve files relative to the bundle). */
  resolveUrl(url: string): string;
}

export class Emitter<T> {
  private subs = new Set<(v: T) => void>();
  on(cb: (v: T) => void): () => void {
    this.subs.add(cb);
    return () => this.subs.delete(cb);
  }
  emit(v: T): void {
    for (const cb of this.subs) {
      try {
        cb(v);
      } catch (e) {
        console.error(e);
      }
    }
  }
}
