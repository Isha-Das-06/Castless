// Copy offline assets into public/ before a build: MediaPipe wasm + hand model (no CDN on stage).
import { copyFileSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..");
const out = resolve(root, "public/mediapipe");
mkdirSync(resolve(out, "wasm"), { recursive: true });

const wasmSrc = resolve(root, "node_modules/@mediapipe/tasks-vision/wasm");
for (const f of readdirSync(wasmSrc)) copyFileSync(resolve(wasmSrc, f), resolve(out, "wasm", f));

const model = resolve(root, "../assets/hand_landmarker.task");
if (existsSync(model)) copyFileSync(model, resolve(out, "hand_landmarker.task"));
else console.warn("assets/hand_landmarker.task is missing: hand tracking will not start");
console.log("mediapipe assets ->", out);
