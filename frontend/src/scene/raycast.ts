import * as THREE from "three";
import { acceleratedRaycast, computeBoundsTree, disposeBoundsTree } from "three-mesh-bvh";

// three-mesh-bvh: fast raycasts on 100k+ triangle meshes (hover probe, sticker placement).
// eslint-disable-next-line @typescript-eslint/no-explicit-any
(THREE.BufferGeometry.prototype as any).computeBoundsTree = computeBoundsTree;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
(THREE.BufferGeometry.prototype as any).disposeBoundsTree = disposeBoundsTree;
THREE.Mesh.prototype.raycast = acceleratedRaycast;

export interface Probe {
  point: THREE.Vector3; // mm, ArmFrame
  normal: THREE.Vector3;
  value: number | null;
}

export function ensureBvh(mesh: THREE.Mesh): void {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const g = mesh.geometry as any;
  if (!g.boundsTree) g.computeBoundsTree();
}

/** Raycast in normalised device coords; returns the hit in the mesh's local (mm) frame. */
export function probe(mesh: THREE.Mesh, camera: THREE.Camera, ndc: THREE.Vector2): Probe | null {
  ensureBvh(mesh);
  const rc = new THREE.Raycaster();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (rc as any).firstHitOnly = true;
  rc.setFromCamera(ndc, camera);
  const hit = rc.intersectObject(mesh, false)[0];
  if (!hit || !hit.face) return null;
  const local = mesh.worldToLocal(hit.point.clone());
  const attr = mesh.geometry.getAttribute("aValue") as THREE.BufferAttribute | undefined;
  let value: number | null = null;
  if (attr) {
    // the BVH raycast does not always fill hit.barycoord: compute it from the triangle
    const { a, b, c } = hit.face;
    const pos = mesh.geometry.getAttribute("position") as THREE.BufferAttribute;
    const tri = new THREE.Triangle(
      new THREE.Vector3().fromBufferAttribute(pos, a),
      new THREE.Vector3().fromBufferAttribute(pos, b),
      new THREE.Vector3().fromBufferAttribute(pos, c),
    );
    const bc = tri.getBarycoord(local, new THREE.Vector3());
    if (bc) value = attr.getX(a) * bc.x + attr.getX(b) * bc.y + attr.getX(c) * bc.z;
  }
  return { point: local, normal: hit.face.normal.clone(), value };
}
