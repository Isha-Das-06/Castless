// Presenter keys (plan section 8). PgUp/PgDn also come from a presentation clicker.
import { useStore } from "../state/store";
import { session } from "./session";
import { nextStep, stepByKey } from "./steps";

let lastR = 0;

export type KeyAction =
  | { kind: "step"; to: string }
  | { kind: "main" }
  | { kind: "mode" }
  | { kind: "panic" }
  | { kind: "reset" }
  | { kind: "toggle"; what: "handTracking" | "webcam" | "heatmap" | "comfort" | "debug" }
  | { kind: "tape" }
  | { kind: "qr" }
  | { kind: "camera" }
  | { kind: "theme" }
  | { kind: "record" }
  | { kind: "video" }
  | null;

/** Pure key -> action mapping (unit tested). */
export function mapKey(e: { key: string; shiftKey: boolean }, step: string, now: number): KeyAction {
  const k = e.key;
  const byNum = stepByKey(k);
  if (byNum) return { kind: "step", to: byNum };
  switch (k) {
    case "ArrowRight":
    case "PageDown":
      return { kind: "step", to: nextStep(step as never, 1) };
    case "ArrowLeft":
    case "PageUp":
      return { kind: "step", to: nextStep(step as never, -1) };
    case " ":
      return { kind: "main" };
    case "d":
    case "D":
      return { kind: "mode" };
    case "x":
    case "X":
      return { kind: "panic" };
    case "r":
    case "R": {
      const double = now - lastR < 1000;
      lastR = now;
      return double ? { kind: "reset" } : null;
    }
    case "h":
    case "H":
      return { kind: "toggle", what: "handTracking" };
    case "c":
    case "C":
      return { kind: "toggle", what: "webcam" };
    case "f":
    case "F":
      return { kind: "toggle", what: "heatmap" };
    case "p":
    case "P":
      return { kind: "toggle", what: "comfort" };
    case "`":
      return { kind: "toggle", what: "debug" };
    case "m":
    case "M":
      return { kind: "tape" };
    case "q":
    case "Q":
      return { kind: "qr" };
    case "z":
    case "Z":
      return { kind: "camera" };
    case "t":
    case "T":
      return { kind: "theme" };
    case "S":
      return e.shiftKey ? { kind: "record" } : null;
    case "v":
    case "V":
      return { kind: "video" };
    default:
      return null;
  }
}

export const keyEvents = new EventTarget();

export function installKeyboard(): () => void {
  const onKey = (e: KeyboardEvent) => {
    const t = e.target as HTMLElement | null;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA") && (t as HTMLInputElement).type !== "range") return;
    const s = useStore.getState();
    const a = mapKey(e, s.step, performance.now());
    if (!a) return;
    e.preventDefault();
    switch (a.kind) {
      case "step":
        s.setStep(a.to as never);
        void session.ensure(a.to as never);
        break;
      case "main":
        session.mainAction(s.step);
        break;
      case "mode":
        session.toggleMode();
        break;
      case "panic":
        if (s.transport === "replay") session.reconnect();
        else session.panic();
        break;
      case "reset":
        s.reset();
        break;
      case "video":
        useStore.setState({ videoView: !s.videoView });
        break;
      case "toggle":
        s.toggle(a.what);
        if (a.what === "comfort") useStore.setState({ comfortAfter: true });
        break;
      case "theme":
        s.setTheme(s.theme === "dark" ? "light" : "dark");
        break;
      case "camera":
        useStore.setState({ cameraPreset: s.cameraPreset + 1 });
        break;
      case "record": {
        const on = session.toggleRecording();
        useStore.setState({
          toasts: [...s.toasts, { id: Date.now(), code: "REC", message: on ? "Recording the stream (Shift+S to save)" : "Saved ws_log.jsonl" }],
        });
        break;
      }
      default:
        keyEvents.dispatchEvent(new CustomEvent(a.kind));
    }
  };
  window.addEventListener("keydown", onKey);
  return () => window.removeEventListener("keydown", onKey);
}
