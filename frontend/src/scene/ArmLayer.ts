import * as THREE from "three";

import type { CMesh } from "../net/cmesh";
import type { LandmarkPoints } from "../net/protocol";
import type { HeatKind } from "./colormaps";
import { createHeatmapMaterial } from "./heatmapMaterial";
import { geometryFromCmesh, setValueAttr } from "./meshes";

/** The scanned arm: neutral grey at 35 % opacity, never skin-coloured (plan section 8). */
export class ArmLayer {
  readonly object = new THREE.Group();
  private mesh: THREE.Mesh | null = null;
  private cm: CMesh | null = null;
  private heat = createHeatmapMaterial({ color: "#9AA0A8", opacity: 0.35 });
  private pins = new THREE.Group();

  constructor() {
    this.heat.material.depthWrite = false;
    this.object.add(this.pins);
  }

  set(cm: CMesh): void {
    if (this.mesh) {
      this.object.remove(this.mesh);
      this.mesh.geometry.dispose();
    }
    this.cm = cm;
    this.mesh = new THREE.Mesh(geometryFromCmesh(cm), this.heat.material);
    this.mesh.renderOrder = 1;
    this.object.add(this.mesh);
  }

  /** Colour by an attribute (rescan distance, pressure proxy) or back to plain grey. */
  showHeat(kind: HeatKind | null, attr?: string, opacity = 1): void {
    const u = this.heat.uniforms;
    if (!kind || !this.cm || !this.mesh || !setValueAttr(this.mesh.geometry, this.cm, attr ?? kind)) {
      u.uHeat.value = 0;
      this.heat.material.opacity = 0.35;
      this.heat.material.depthWrite = false;
      return;
    }
    this.heat.setKind(kind);
    u.uHeat.value = 1;
    this.heat.material.opacity = opacity;
    this.heat.material.transparent = opacity < 1;
    this.heat.material.depthWrite = opacity >= 1;
  }

  setLandmarks(lm: LandmarkPoints | null): void {
    this.pins.clear();
    if (!lm) return;
    const geo = new THREE.SphereGeometry(2.6, 16, 12);
    const mat = new THREE.MeshStandardMaterial({ color: "#F4F1EA", emissive: "#3a3a3a" });
    for (const p of Object.values(lm)) {
      const m = new THREE.Mesh(geo, mat);
      m.position.set(p[0], p[1], p[2]);
      this.pins.add(m);
    }
  }

  get geometry(): THREE.BufferGeometry | null {
    return this.mesh?.geometry ?? null;
  }

  get bounds(): THREE.Box3 | null {
    return this.mesh?.geometry.boundingBox ?? null;
  }
}
