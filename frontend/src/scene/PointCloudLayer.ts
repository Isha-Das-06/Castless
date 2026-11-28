import * as THREE from "three";

import type { PointFrame } from "../net/pointFrame";
import { hexToRgb, OKABE } from "./colormaps";

const MAX_POINTS = 150_000;
const COVERED_OBS = 3;
const POINT_SIZE_M = 0.003;

/** One preallocated buffer; each frame is a full snapshot drawn with setDrawRange. */
export class PointCloudLayer {
  readonly object: THREE.Points;
  private geo = new THREE.BufferGeometry();
  private pos = new Float32Array(MAX_POINTS * 3);
  private covered = new Float32Array(MAX_POINTS);
  private mat: THREE.ShaderMaterial;

  constructor() {
    this.geo.setAttribute("position", new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    this.geo.setAttribute("aCovered", new THREE.BufferAttribute(this.covered, 1).setUsage(THREE.DynamicDrawUsage));
    this.geo.setDrawRange(0, 0);
    this.mat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uGood: { value: new THREE.Color(...hexToRgb(OKABE.green)) },
        uBad: { value: new THREE.Color(...hexToRgb(OKABE.vermilion)) },
        uSize: { value: 2.6 },
      },
      vertexShader: `
        attribute float aCovered;
        varying float vCovered;
        uniform float uSize;
        void main() {
          vCovered = aCovered;
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = uSize * (1.0 / -mv.z);
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `
        uniform float uTime;
        uniform vec3 uGood;
        uniform vec3 uBad;
        varying float vCovered;
        void main() {
          vec2 c = gl_PointCoord - 0.5;
          if (dot(c, c) > 0.25) discard;
          float pulse = 0.55 + 0.45 * sin(uTime * 5.0);
          vec3 col = mix(uBad * pulse, uGood, vCovered);
          gl_FragColor = vec4(col, 1.0);
        }`,
    });
    this.object = new THREE.Points(this.geo, this.mat);
    this.object.frustumCulled = false;
  }

  update(frame: PointFrame): void {
    const n = Math.min(frame.count, MAX_POINTS);
    this.pos.set(frame.xyz.subarray(0, n * 3));
    for (let i = 0; i < n; i++) this.covered[i] = frame.obs[i] >= COVERED_OBS ? 1 : 0;
    const p = this.geo.getAttribute("position") as THREE.BufferAttribute;
    const c = this.geo.getAttribute("aCovered") as THREE.BufferAttribute;
    p.clearUpdateRanges();
    p.addUpdateRange(0, n * 3);
    p.needsUpdate = true;
    c.clearUpdateRanges();
    c.addUpdateRange(0, n);
    c.needsUpdate = true;
    this.geo.setDrawRange(0, n);
    this.geo.computeBoundingSphere();
  }

  clear(): void {
    this.geo.setDrawRange(0, 0);
  }

  /** ``pixelsPerMetreAtUnitDepth`` = viewport height / (2 tan(fov / 2)); points are ~3 mm wide. */
  tick(t: number, pixelsPerMetreAtUnitDepth: number): void {
    this.mat.uniforms.uTime.value = t;
    this.mat.uniforms.uSize.value = POINT_SIZE_M * pixelsPerMetreAtUnitDepth;
  }

  get count(): number {
    return this.geo.drawRange.count;
  }
}
