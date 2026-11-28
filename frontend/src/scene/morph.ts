import gsap from "gsap";
import * as THREE from "three";

import type { CMesh } from "../net/cmesh";
import { createHeatmapMaterial } from "./heatmapMaterial";

/**
 * Two morph layers built on morphTargetInfluences:
 *  - the timeline: scan A's skin morphing to scan B (per-vertex ``delta``), coloured by change;
 *  - the unroll: the splint's inner surface morphing to its flat pattern (``flat_uv``), coloured by
 *    area distortion.
 */
export class MorphLayer {
  readonly object = new THREE.Group();
  private mesh: THREE.Mesh | null = null;
  private heat = createHeatmapMaterial({ color: "#9AA0A8", kind: "dist" });

  setTimeline(cm: CMesh): void {
    const d = cm.attrs.delta;
    if (!d) return;
    const target = new Float32Array(cm.positions.length);
    const mag = new Float32Array(cm.nv);
    for (let i = 0; i < cm.nv; i++) {
      for (let k = 0; k < 3; k++) target[i * 3 + k] = cm.positions[i * 3 + k] + d.data[i * 3 + k];
      mag[i] = Math.hypot(d.data[i * 3], d.data[i * 3 + 1], d.data[i * 3 + 2]);
    }
    this.build(cm, target, mag, "dist");
  }

  setUnroll(cm: CMesh): void {
    const uv = cm.attrs.flat_uv;
    if (!uv) return;
    const n = cm.nv;
    let minY = Infinity;
    let zMid = 0;
    let uMid = 0;
    let vMid = 0;
    for (let i = 0; i < n; i++) {
      minY = Math.min(minY, cm.positions[i * 3 + 1]);
      zMid += cm.positions[i * 3 + 2] / n;
      uMid += uv.data[i * 2] / n;
      vMid += uv.data[i * 2 + 1] / n;
    }
    const target = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      target[i * 3] = uv.data[i * 2] - uMid;
      target[i * 3 + 1] = minY - 25;
      target[i * 3 + 2] = uv.data[i * 2 + 1] - vMid + zMid;
    }
    const dist = cm.attrs.distortion?.data ?? new Float32Array(n);
    this.build(cm, target, dist, "pressure", 1 / 3); // 0..3 % distortion on the 0..1 scale
  }

  private build(cm: CMesh, target: Float32Array, values: Float32Array, kind: "dist" | "pressure", scale = 1): void {
    if (this.mesh) {
      this.object.remove(this.mesh);
      this.mesh.geometry.dispose();
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(cm.positions, 3));
    g.setIndex(new THREE.BufferAttribute(cm.indices, 1));
    const v = scale === 1 ? values : values.map((x) => x * scale);
    g.setAttribute("aValue", new THREE.BufferAttribute(v, 1));
    g.morphAttributes.position = [new THREE.BufferAttribute(target, 3)];
    g.computeVertexNormals();
    g.computeBoundingBox();
    this.heat.setKind(kind);
    this.heat.uniforms.uHeat.value = 1;
    this.mesh = new THREE.Mesh(g, this.heat.material);
    this.mesh.morphTargetInfluences = [0];
    this.object.add(this.mesh);
  }

  set(t: number): void {
    if (this.mesh?.morphTargetInfluences) this.mesh.morphTargetInfluences[0] = t;
  }

  animateTo(t: number, seconds = 1.6): void {
    const inf = this.mesh?.morphTargetInfluences;
    if (!inf) return;
    const o = { v: inf[0] };
    gsap.to(o, { v: t, duration: seconds, ease: "power2.inOut", onUpdate: () => (inf[0] = o.v) });
  }

  get bounds(): THREE.Box3 | null {
    return this.mesh?.geometry.boundingBox ?? null;
  }
}
