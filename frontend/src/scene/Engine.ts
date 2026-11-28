import gsap from "gsap";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

import { fetchCmesh, type CMesh } from "../net/cmesh";
import type { PointFrame } from "../net/pointFrame";
import type { LandmarkPoints } from "../net/protocol";
import { ArmLayer } from "./ArmLayer";
import { CameraRig } from "./cameraRig";
import { MorphLayer } from "./morph";
import type { HeatKind } from "./colormaps";
import { PointCloudLayer } from "./PointCloudLayer";
import { probe, type Probe } from "./raycast";
import { SplintLayer } from "./SplintLayer";
import { geometryFromCmesh } from "./meshes";

export interface LayerVisibility {
  points: boolean;
  arm: boolean;
  splint: boolean;
  old: boolean;
  timeline: boolean;
  unroll: boolean;
  under: boolean;
}

/**
 * The imperative three.js core. Geometry arrives in ArmFrame millimetres; one root group applies
 * scale 0.001 so the scene is in metres (decision 1.4). No shadows, pixelRatio <= 1.5,
 * RoomEnvironment lighting (plan section 6).
 */
export class Engine {
  readonly renderer: THREE.WebGLRenderer;
  readonly scene = new THREE.Scene();
  readonly root = new THREE.Group();
  readonly rig: CameraRig;
  readonly points = new PointCloudLayer();
  readonly arm = new ArmLayer();
  readonly splint = new SplintLayer();
  readonly old = new SplintLayer();
  readonly timeline = new MorphLayer();
  readonly unroll = new MorphLayer();
  /** The estimated palm side (hidden from the phone), drawn faintly under the arm. */
  readonly under = new THREE.Group();
  private underMat = new THREE.MeshStandardMaterial({ color: "#56B4E9", transparent: true, opacity: 0.28,
    depthWrite: false, side: THREE.DoubleSide, roughness: 0.9 });
  readonly clip = new THREE.Plane(new THREE.Vector3(0, -1, 0), 1e6);
  private sweep: gsap.core.Tween | null = null;
  private clock = new THREE.Clock();
  private raf = 0;
  private ro: ResizeObserver;
  private loads = new Map<string, AbortController>();
  private ndc = new THREE.Vector2();
  onProbe: ((p: Probe | null) => void) | null = null;
  frameTimes: number[] = [];

  constructor(private container: HTMLElement) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: false });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.appendChild(this.renderer.domElement);
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.root.scale.setScalar(0.001);
    this.scene.add(this.root);
    this.root.add(this.points.object, this.arm.object, this.splint.object, this.old.object, this.timeline.object,
      this.unroll.object, this.under);
    this.renderer.localClippingEnabled = true;
    this.old.setWireframe(true);
    this.rig = new CameraRig(this.renderer.domElement);
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(container);
    this.resize();
    this.renderer.domElement.addEventListener("pointermove", this.onPointer);
    this.renderer.domElement.addEventListener("pointerleave", () => this.onProbe?.(null));
    this.loop();
  }

  private loop = () => {
    this.raf = requestAnimationFrame(this.loop);
    const dt = this.clock.getDelta();
    const t = this.clock.elapsedTime;
    this.frameTimes.push(dt);
    if (this.frameTimes.length > 120) this.frameTimes.shift();
    const cam = this.rig.camera;
    this.points.tick(t, this.renderer.domElement.height / (2 * Math.tan(THREE.MathUtils.degToRad(cam.fov / 2))));
    this.rig.update();
    this.renderer.render(this.scene, this.rig.camera);
  };

  private resize(): void {
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = "100%";
    this.renderer.domElement.style.height = "100%";
    this.rig.resize(w, h);
  }

  private onPointer = (ev: PointerEvent) => {
    if (!this.onProbe) return;
    const r = this.renderer.domElement.getBoundingClientRect();
    this.ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    const m = this.splint.mesh;
    this.onProbe(m && this.splint.object.visible ? probe(m, this.rig.camera, this.ndc) : null);
  };

  // ------------------------------------------------------------------ data

  setPoints(f: PointFrame): void {
    this.points.update(f);
  }

  /** Fetch a cmesh once per key; a newer request for the same key aborts the older one. */
  async fetch(key: string, url: string): Promise<CMesh | null> {
    this.loads.get(key)?.abort();
    const ac = new AbortController();
    this.loads.set(key, ac);
    try {
      return await fetchCmesh(url, ac.signal);
    } catch (e) {
      if ((e as Error).name !== "AbortError") console.error(e);
      return null;
    }
  }

  async loadSkin(url: string): Promise<boolean> {
    const cm = await this.fetch("skin", url);
    if (!cm) return false;
    this.arm.set(cm);
    return true;
  }

  async loadSplint(url: string, opts: { grow?: boolean; print?: boolean; heatAttr?: string; kind?: HeatKind } = {}): Promise<boolean> {
    const cm = await this.fetch("splint", url);
    if (!cm) return false;
    this.splint.show(cm, opts);
    return true;
  }

  async loadOld(url: string, heatAttr = "clearance_mm"): Promise<boolean> {
    const cm = await this.fetch("old", url);
    if (!cm) return false;
    this.old.show(cm, { heatAttr, kind: "clearance" });
    return true;
  }

  setLandmarks(lm: LandmarkPoints | null): void {
    this.arm.setLandmarks(lm);
  }

  async loadMorph(url: string): Promise<boolean> {
    const cm = await this.fetch("morph", url);
    if (!cm) return false;
    this.timeline.setTimeline(cm);
    return true;
  }

  async loadUnroll(url: string): Promise<boolean> {
    const cm = await this.fetch("unroll", url);
    if (!cm) return false;
    this.unroll.setUnroll(cm);
    return true;
  }

  /** Slicer view: a clip plane sweeps up through the splint like layers being printed. */
  setSlicerSweep(on: boolean): void {
    this.sweep?.kill();
    this.sweep = null;
    const m = this.splint.mesh;
    const mat = m?.material as THREE.Material | undefined;
    if (!m || !mat) return;
    if (!on) {
      mat.clippingPlanes = null;
      mat.needsUpdate = true;
      return;
    }
    const bb = m.geometry.boundingBox!;
    mat.clippingPlanes = [this.clip];
    mat.needsUpdate = true;
    // plane in world metres: keep y <= h
    const st = { h: bb.min.y * 0.001 };
    this.clip.constant = st.h;
    this.sweep = gsap.to(st, {
      h: bb.max.y * 0.001 + 0.002,
      duration: 4,
      ease: "none",
      repeat: -1,
      repeatDelay: 0.8,
      onUpdate: () => {
        this.clip.constant = st.h;
      },
    });
  }

  setVisible(v: Partial<LayerVisibility>): void {
    if (v.points !== undefined) this.points.object.visible = v.points;
    if (v.arm !== undefined) this.arm.object.visible = v.arm;
    if (v.splint !== undefined) this.splint.object.visible = v.splint;
    if (v.old !== undefined) this.old.object.visible = v.old;
    if (v.timeline !== undefined) this.timeline.object.visible = v.timeline;
    if (v.unroll !== undefined) this.unroll.object.visible = v.unroll;
    if (v.under !== undefined) this.under.visible = v.under;
  }

  async loadUnder(url: string): Promise<boolean> {
    const cm = await this.fetch("under", url);
    if (!cm) return false;
    for (const c of this.under.children) (c as THREE.Mesh).geometry.dispose();
    this.under.clear();
    const m = new THREE.Mesh(geometryFromCmesh(cm), this.underMat);
    m.renderOrder = 0;
    this.under.add(m);
    return true;
  }

  frameArm(seconds = 0.8, from?: [number, number, number]): void {
    const bb = this.arm.bounds ?? this.splint.mesh?.geometry.boundingBox;
    if (!bb) return;
    const box = bb.clone();
    box.min.multiplyScalar(0.001);
    box.max.multiplyScalar(0.001);
    this.rig.frame(box, seconds, from);
  }

  fps(): number {
    if (!this.frameTimes.length) return 0;
    const avg = this.frameTimes.reduce((a, b) => a + b, 0) / this.frameTimes.length;
    return avg > 0 ? 1 / avg : 0;
  }

  dispose(): void {
    cancelAnimationFrame(this.raf);
    this.ro.disconnect();
    this.renderer.domElement.removeEventListener("pointermove", this.onPointer);
    this.renderer.dispose();
    this.container.removeChild(this.renderer.domElement);
  }
}
