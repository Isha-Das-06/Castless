import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

import { session } from "../app/session";
import { fetchCmesh } from "../net/cmesh";
import { createHeatmapMaterial } from "../scene/heatmapMaterial";
import { geometryFromCmesh } from "../scene/meshes";

interface VideoInfo {
  wh: [number, number];
  K: number[][];
  fps: number;
  frames: { i: number; T: number[] }[];
}

/**
 * The recording, with the splint drawn onto the real arm. Each frame carries the phone's pose in
 * ArmFrame (mm) and the colour camera's intrinsics, so a three.js camera set to exactly that pose and
 * lens puts the splint where it will sit. The scanned skin is drawn depth-only (invisible), so the
 * arm hides the parts of the splint behind it.
 */
export interface VideoSource {
  id: string;
  label: string;
}

export function VideoOverlay(props: {
  scanId: string | null;
  skinUrl: string | null | undefined;
  splintUrl: string | null | undefined;
  /** row-major 4x4 from the splint's frame to the video scan's ArmFrame (e.g. the old splint on a rescan) */
  splintToScan?: number[] | null;
  label?: string;
  sources?: VideoSource[];
  source?: string;
  onSource?: (id: string) => void;
  /** the recording as uploaded, before any scan: just the video, nothing drawn on it */
  raw?: boolean;
}) {
  const { scanId, skinUrl, splintToScan } = props;
  const meshUrl = props.splintUrl;
  const matKey = splintToScan ? splintToScan.map((v) => v.toFixed(4)).join(",") : "";
  const [info, setInfo] = useState<VideoInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [showSplint, setShowSplint] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const imgs = useRef<HTMLImageElement[]>([]);
  const three = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    cam: THREE.PerspectiveCamera;
    splint: THREE.Group;
    occluder: THREE.Group;
  } | null>(null);

  // frames + poses
  useEffect(() => {
    if (!scanId) return;
    let live = true;
    setInfo(null);
    setErr(null);
    fetch(session.url(`/api/scans/${scanId}/video${props.raw ? "?raw=1" : ""}`) ?? "")
      .then(async (r) => (r.ok ? r.json() : Promise.reject(new Error((await r.json()).detail ?? r.statusText))))
      .then((j: VideoInfo) => {
        if (!live) return;
        imgs.current = j.frames.map((f) => {
          const im = new Image();
          im.decoding = "async";
          im.src = session.url(`/api/scans/${scanId}/rgb/${f.i}.jpg`) ?? "";
          return im;
        });
        setFrame(0);
        setInfo(j);
      })
      .catch((e: Error) => live && setErr(e.message));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scanId, props.raw]);

  // three.js scene (own renderer: the main engine keeps the right-hand view)
  useEffect(() => {
    if (!canvas.current) return;
    const renderer = new THREE.WebGLRenderer({ canvas: canvas.current, alpha: true, antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    renderer.setClearColor(0x000000, 0);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8478, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(80, 300, 120);
    scene.add(sun);
    const cam = new THREE.PerspectiveCamera();
    cam.matrixAutoUpdate = false;
    const splint = new THREE.Group();
    const occluder = new THREE.Group();
    scene.add(occluder, splint);
    three.current = { renderer, scene, cam, splint, occluder };
    return () => {
      renderer.dispose();
      three.current = null;
    };
  }, []);

  // the splint (follows every slider change)
  useEffect(() => {
    const t = three.current;
    const url = session.url(meshUrl);
    if (!t || !url) return;
    const ac = new AbortController();
    fetchCmesh(url, ac.signal)
      .then((cm) => {
        t.splint.clear();
        // the old splint on a rescan carries its clearance: colour it (red = now too tight)
        const fit = "clearance_mm" in cm.attrs;
        let mat: THREE.Material;
        if (fit) {
          const heat = createHeatmapMaterial({ color: "#EDE8DF", kind: "clearance" });
          heat.uniforms.uHeat.value = 1;
          mat = heat.material;
        } else {
          mat = new THREE.MeshStandardMaterial({ color: "#EDE8DF", roughness: 0.55, side: THREE.DoubleSide });
        }
        const m = new THREE.Mesh(geometryFromCmesh(cm, fit ? "clearance_mm" : undefined), mat);
        m.renderOrder = 2;
        t.splint.add(m);
        t.splint.matrixAutoUpdate = false;
        if (splintToScan && splintToScan.length === 16) {
          t.splint.matrix.set(...(splintToScan as [number, number, number, number, number, number, number, number,
            number, number, number, number, number, number, number, number]));
        } else {
          t.splint.matrix.identity();
        }
        t.splint.matrixWorldNeedsUpdate = true;
        draw();
      })
      .catch(() => undefined);
    return () => ac.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [meshUrl, matKey]);

  // the arm, depth only: hides the splint behind it without drawing anything
  useEffect(() => {
    const t = three.current;
    const url = session.url(skinUrl);
    if (!t || !url) return;
    const ac = new AbortController();
    fetchCmesh(url, ac.signal)
      .then((cm) => {
        t.occluder.clear();
        const mat = new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide });
        mat.polygonOffset = true; // the splint sits 1 mm off the skin: keep the skin a hair behind
        mat.polygonOffsetFactor = 2;
        mat.polygonOffsetUnits = 2;
        const m = new THREE.Mesh(geometryFromCmesh(cm), mat);
        m.renderOrder = 1;
        t.occluder.add(m);
        draw();
      })
      .catch(() => undefined);
    return () => ac.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [skinUrl]);

  // playback
  useEffect(() => {
    if (!info || !playing) return;
    const id = setInterval(() => setFrame((f) => (f + 1) % info.frames.length), 1000 / Math.min(info.fps, 20));
    return () => clearInterval(id);
  }, [info, playing]);

  useEffect(() => draw());

  function draw() {
    const t = three.current;
    const c = canvas.current;
    if (!t || !c || !info) return;
    const f = info.frames[frame];
    if (!f) return;
    const [w, h] = info.wh;
    const cw = c.clientWidth;
    const ch = c.clientHeight;
    if (cw === 0 || ch === 0) return;
    t.renderer.setSize(cw, ch, false);
    // camera pose: ARKit camera axes match three.js (x right, y up, looking down -z)
    t.cam.matrixWorld.set(...(f.T as [number, number, number, number, number, number, number, number,
      number, number, number, number, number, number, number, number]));
    t.cam.matrixWorldInverse.copy(t.cam.matrixWorld).invert();
    // lens: the colour camera's intrinsics (pixel centres at integer coordinates)
    const [fx, fy, cx, cy] = [info.K[0][0], info.K[1][1], info.K[0][2], info.K[1][2]];
    const n = 10;
    const far = 3000;
    t.cam.projectionMatrix.set(
      (2 * fx) / w, 0, 1 - (2 * (cx + 0.5)) / w, 0,
      0, (2 * fy) / h, (2 * (cy + 0.5)) / h - 1, 0,
      0, 0, -(far + n) / (far - n), (-2 * far * n) / (far - n),
      0, 0, -1, 0,
    );
    t.cam.projectionMatrixInverse.copy(t.cam.projectionMatrix).invert();
    t.splint.visible = showSplint;
    t.renderer.render(t.scene, t.cam);
  }

  // phones are usually held upright: ARKit frames are landscape, so turn the picture to match
  const rot = (() => {
    const f = info?.frames[Math.floor((info?.frames.length ?? 0) / 2)];
    if (!f) return 0;
    const xUp = f.T[4]; // camera x axis . arm up (row 1, column 0)
    const yUp = f.T[5];
    return Math.abs(xUp) > Math.abs(yUp) ? (xUp > 0 ? -90 : 90) : 0;
  })();
  const ar = info ? info.wh[0] / info.wh[1] : 4 / 3;
  const shown = rot ? 1 / ar : ar;
  const img = info ? imgs.current[frame]?.src : undefined;

  return (
    <div className="video-pane">
      <div className="video-stage" ref={box}>
        {/* one stable canvas: the renderer is bound to it once */}
        <div className="video-fit" style={{ aspectRatio: String(shown), ["--ar" as string]: shown, visibility: info ? "visible" : "hidden" }}>
          <div
            className="video-rot"
            style={{
              width: rot ? `${100 / shown}%` : "100%",
              height: rot ? `${100 * shown}%` : "100%",
              transform: `translate(-50%, -50%) rotate(${rot}deg)`,
            }}
          >
            {img && <img src={img} alt="" draggable={false} />}
            <canvas ref={canvas} />
          </div>
        </div>
        {(err || !info) && (
          <p className="hint video-msg">{err ? `No video for this scan: ${err}` : "Loading your recording…"}</p>
        )}
      </div>
      <div className="video-bar">
        <button className="tab" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause" : "Play"}>
          {playing ? "❚❚" : "▶"}
        </button>
        <input
          type="range"
          min={0}
          max={Math.max((info?.frames.length ?? 1) - 1, 0)}
          value={frame}
          onChange={(e) => {
            setPlaying(false);
            setFrame(Number(e.target.value));
          }}
          aria-label="Frame"
        />
        {meshUrl && (
          <button className={`tab ${showSplint ? "on" : ""}`} onClick={() => setShowSplint((s) => !s)}>
            Splint
          </button>
        )}
        {props.sources?.map((s) => (
          <button key={s.id} className={`tab ${props.source === s.id ? "on" : ""}`} onClick={() => props.onSource?.(s.id)}>
            {s.label}
          </button>
        ))}
      </div>
      <div className="video-label">{props.label ?? "Your recording · splint drawn on your arm"}</div>
    </div>
  );
}
