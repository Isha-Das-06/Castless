import * as THREE from "three";

import type { CMesh } from "../net/cmesh";
import type { HeatKind } from "./colormaps";
import { crossfade, playGrow, playPrint } from "./grow";
import { createHeatmapMaterial } from "./heatmapMaterial";
import { geometryFromCmesh } from "./meshes";

const SPLINT_WHITE = "#EDE8DF";

interface Slot {
  mesh: THREE.Mesh;
  heat: ReturnType<typeof createHeatmapMaterial>;
  cm: CMesh;
}

/** The splint: warm white, optional gap heatmap, grow-in on first show, 300 ms crossfades after. */
export class SplintLayer {
  readonly object = new THREE.Group();
  private current: Slot | null = null;
  private heatOn = true;
  private heatKind: HeatKind = "gap";
  private wire = false;

  show(cm: CMesh, opts: { grow?: boolean; print?: boolean; heatAttr?: string; kind?: HeatKind } = {}): void {
    const heat = createHeatmapMaterial({ color: SPLINT_WHITE, kind: opts.kind ?? this.heatKind });
    const geo = geometryFromCmesh(cm, opts.heatAttr ?? "gap_mm");
    const mesh = new THREE.Mesh(geo, heat.material);
    mesh.renderOrder = 2;
    heat.material.wireframe = this.wire;
    this.applyHeat(heat);
    const prev = this.current;
    this.current = { mesh, heat, cm };
    this.object.add(mesh);
    const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (opts.grow && !reduced) {
      if (prev) this.drop(prev);
      const bb = geo.boundingBox!;
      playGrow(heat.uniforms, bb.min.z, bb.max.z);
    } else if (opts.print && !reduced) {
      const bb = geo.boundingBox!;
      if (prev) {
        // the old splint stays as a faint ghost while the new one prints up through it
        prev.heat.material.transparent = true;
        prev.heat.material.opacity = 0.18;
        prev.heat.material.depthWrite = false;
      }
      playPrint(heat.uniforms, bb.min.y, bb.max.y, () => {
        if (prev && this.current?.mesh !== prev.mesh) this.drop(prev);
      });
    } else if (prev) {
      heat.material.transparent = true;
      prev.heat.material.transparent = true;
      crossfade(prev.heat.material, heat.material).eventCallback("onComplete", () => {
        heat.material.transparent = false;
        this.drop(prev);
      });
    }
  }

  private drop(s: Slot): void {
    this.object.remove(s.mesh);
    s.mesh.geometry.dispose();
    s.heat.material.dispose();
  }

  setHeat(on: boolean, kind?: HeatKind): void {
    this.heatOn = on;
    if (kind) this.heatKind = kind;
    if (this.current) {
      if (kind) this.current.heat.setKind(kind);
      this.applyHeat(this.current.heat);
    }
  }

  setWireframe(on: boolean): void {
    this.wire = on;
    if (this.current) this.current.heat.material.wireframe = on;
  }

  private applyHeat(h: ReturnType<typeof createHeatmapMaterial>): void {
    h.uniforms.uHeat.value = this.heatOn ? 1 : 0;
  }

  clear(): void {
    if (this.current) this.drop(this.current);
    this.current = null;
  }

  get mesh(): THREE.Mesh | null {
    return this.current?.mesh ?? null;
  }

  get cmesh(): CMesh | null {
    return this.current?.cm ?? null;
  }
}
