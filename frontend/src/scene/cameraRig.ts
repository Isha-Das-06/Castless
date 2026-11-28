import gsap from "gsap";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

/** Camera presets in metres (the scene root is scaled mm -> m). ArmFrame: +y up, +z towards the elbow. */
export const PRESETS: { name: string; pos: [number, number, number]; target: [number, number, number] }[] = [
  { name: "three-quarter", pos: [0.26, 0.24, 0.3], target: [0, 0, 0.03] },
  { name: "top", pos: [0.0, 0.42, 0.03], target: [0, 0, 0.03] },
  { name: "side", pos: [0.38, 0.06, 0.04], target: [0, 0, 0.03] },
  { name: "hand", pos: [0.14, 0.16, -0.18], target: [0, 0, -0.05] },
];

export class CameraRig {
  readonly camera: THREE.PerspectiveCamera;
  readonly controls: OrbitControls;
  private turntable = false;

  constructor(dom: HTMLElement) {
    this.camera = new THREE.PerspectiveCamera(38, 1, 0.01, 10);
    this.controls = new OrbitControls(this.camera, dom);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.minDistance = 0.08;
    this.controls.maxDistance = 1.2;
    this.jump(0, 0);
  }

  jump(i: number, seconds = 0.8): void {
    const p = PRESETS[((i % PRESETS.length) + PRESETS.length) % PRESETS.length];
    if (seconds <= 0) {
      this.camera.position.set(...p.pos);
      this.controls.target.set(...p.target);
      this.controls.update();
      return;
    }
    gsap.to(this.camera.position, { x: p.pos[0], y: p.pos[1], z: p.pos[2], duration: seconds, ease: "power2.inOut" });
    gsap.to(this.controls.target, { x: p.target[0], y: p.target[1], z: p.target[2], duration: seconds, ease: "power2.inOut" });
  }

  /** Frame a bounding box (metres), from the current direction or from ``from`` (any length). */
  frame(box: THREE.Box3, seconds = 0.8, from?: [number, number, number]): void {
    const c = box.getCenter(new THREE.Vector3());
    const r = box.getSize(new THREE.Vector3()).length() / 2;
    const dir = from
      ? new THREE.Vector3(...from).normalize()
      : this.camera.position.clone().sub(this.controls.target).normalize();
    // fit whichever field of view is narrower, so a tall, narrow window does not crop the arm
    const vfov = THREE.MathUtils.degToRad(this.camera.fov);
    const hfov = 2 * Math.atan(Math.tan(vfov / 2) * this.camera.aspect);
    const dist = (r / Math.sin(Math.min(vfov, hfov) / 2)) * 0.9;
    const pos = c.clone().add(dir.multiplyScalar(dist));
    gsap.to(this.camera.position, { x: pos.x, y: pos.y, z: pos.z, duration: seconds, ease: "power2.inOut" });
    gsap.to(this.controls.target, { x: c.x, y: c.y, z: c.z, duration: seconds, ease: "power2.inOut" });
  }

  setTurntable(on: boolean): void {
    this.turntable = on;
    this.controls.autoRotate = on;
    this.controls.autoRotateSpeed = 0.8;
  }

  get isTurntable(): boolean {
    return this.turntable;
  }

  resize(w: number, h: number): void {
    this.camera.aspect = w / Math.max(h, 1);
    this.camera.updateProjectionMatrix();
  }

  update(): void {
    this.controls.update();
  }
}
