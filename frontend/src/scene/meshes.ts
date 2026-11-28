import * as THREE from "three";

import type { CMesh } from "../net/cmesh";

/** BufferGeometry from a decoded cmesh; ``valueAttr`` becomes the ``aValue`` heat scalar. */
export function geometryFromCmesh(m: CMesh, valueAttr?: string): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(m.positions, 3));
  g.setIndex(new THREE.BufferAttribute(m.indices, 1));
  const v = valueAttr ? m.attrs[valueAttr] : undefined;
  g.setAttribute("aValue", new THREE.BufferAttribute(v && v.comps === 1 ? v.data : new Float32Array(m.nv), 1));
  for (const a of Object.values(m.attrs)) {
    if (a.comps === 2 && a.name === "flat_uv") g.setAttribute("aFlat", new THREE.BufferAttribute(a.data, 2));
  }
  g.computeVertexNormals();
  g.computeBoundingBox();
  g.computeBoundingSphere();
  return g;
}

export function setValueAttr(g: THREE.BufferGeometry, m: CMesh, name: string): boolean {
  const a = m.attrs[name];
  if (!a || a.comps !== 1) return false;
  g.setAttribute("aValue", new THREE.BufferAttribute(a.data, 1));
  return true;
}
