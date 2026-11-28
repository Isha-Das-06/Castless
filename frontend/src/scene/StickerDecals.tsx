// Stickers placed on the splint, drawn as colored decals in 3D. The printed splint gets them as a
// raised (embossed) shape in the same white plastic, which is nearly invisible on screen, so this
// shows what was placed and where.
//
// Also: a click (or a hand-tracking pinch) that lands in a vent hole misses the splint mesh. When a
// sticker is picked and the click missed, snap to the nearest solid splint within a few mm.
import { useEffect } from "react";
import * as THREE from "three";
import { DecalGeometry } from "three/examples/jsm/geometries/DecalGeometry.js";

import { engineRef } from "../app/Viewport";
import { session } from "../app/session";
import { useStore } from "../state/store";
import { drawSticker } from "../ui/stickers";
import { ensureBvh } from "./raycast";

const SNAP_MM = 16; // how far from the click ray a solid part of the splint may be (vent cells reach 18 mm, so a click mid-hole still lands)

type StickerLike = { id: string; design: string; pos_mm: number[]; normal: number[]; size_mm?: number; rot_deg?: number };

const textures = new Map<string, THREE.CanvasTexture>();
function textureFor(design: string): THREE.CanvasTexture {
  let t = textures.get(design);
  if (!t) {
    const c = document.createElement("canvas");
    c.width = c.height = 256;
    drawSticker(c.getContext("2d")!, design, 256);
    t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    textures.set(design, t);
  }
  return t;
}

/**
 * The splint's outward surface direction around a point: face normals within NEAR_MM, each turned
 * away from the arm's axis, summed by area. Vent-hole walls point sideways and mostly cancel, so a
 * sticker dropped on a hole's edge still lies flat on the splint.
 */
const NEAR_MM = 10;
function outwardNormal(geo: THREE.BufferGeometry, p: THREE.Vector3): THREE.Vector3 {
  const P = geo.getAttribute("position") as THREE.BufferAttribute;
  const I = geo.index;
  // the arm axis near p: centroid of the splint's vertices in a thin slice at p.z (ArmFrame, +z along the arm)
  let cx = 0;
  let cy = 0;
  let k = 0;
  for (let i = 0; i < P.count; i += 3) {
    if (Math.abs(P.getZ(i) - p.z) < 6) {
      cx += P.getX(i);
      cy += P.getY(i);
      k++;
    }
  }
  const out = k ? new THREE.Vector3(p.x - cx / k, p.y - cy / k, 0) : new THREE.Vector3(0, 1, 0);
  if (out.lengthSq() < 1e-6) out.set(0, 1, 0);
  out.normalize();
  const sum = new THREE.Vector3();
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();
  const n = new THREE.Vector3();
  const tri = I ? I.count : P.count;
  const r2 = NEAR_MM * NEAR_MM;
  for (let t = 0; t < tri; t += 3) {
    const ia = I ? I.getX(t) : t;
    a.fromBufferAttribute(P, ia);
    if (a.distanceToSquared(p) > r2) continue;
    b.fromBufferAttribute(P, I ? I.getX(t + 1) : t + 1);
    c.fromBufferAttribute(P, I ? I.getX(t + 2) : t + 2);
    n.subVectors(c, b).cross(a.clone().sub(b)); // length = 2 * area
    if (n.dot(out) < 0) n.negate();
    sum.add(n);
  }
  return sum.lengthSq() > 1e-9 ? sum.normalize() : out;
}

/** A sticker as a real decal: the icon projected onto the splint surface, curving with it. */
function decal(st: StickerLike, mesh: THREE.Mesh): THREE.Mesh | null {
  const size = (st.size_mm ?? 22) * 1.1;
  const p = new THREE.Vector3(...(st.pos_mm as [number, number, number]));
  if (![p.x, p.y, p.z].every(Number.isFinite)) return null;
  const n = outwardNormal(mesh.geometry, p);
  // the icon's top towards the fingers (-z) where possible
  const up = Math.abs(n.z) > 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(0, 0, -1);
  const x = new THREE.Vector3().crossVectors(up, n).normalize();
  const y = new THREE.Vector3().crossVectors(n, x);
  const q = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, n));
  if (st.rot_deg) q.multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), THREE.MathUtils.degToRad(st.rot_deg)));
  // DecalGeometry works in world space: carry the mesh-space pose across, build, and bring it back
  mesh.updateMatrixWorld(true);
  const pos = new THREE.Vector3();
  const rot = new THREE.Quaternion();
  const scl = new THREE.Vector3();
  mesh.matrixWorld.decompose(pos, rot, scl);
  const wp = p.clone().applyMatrix4(mesh.matrixWorld);
  const wq = rot.clone().multiply(q);
  const depth = 10; // mm: the outer skin of the shell (the inner one faces away and is culled)
  const geo = new DecalGeometry(mesh, wp, new THREE.Euler().setFromQuaternion(wq), new THREE.Vector3(size, size, depth).multiply(scl));
  if (!geo.getAttribute("position")?.count) return null;
  geo.applyMatrix4(mesh.matrixWorld.clone().invert());
  const mat = new THREE.MeshBasicMaterial({
    map: textureFor(st.design),
    transparent: true,
    alphaTest: 0.1,
    side: THREE.FrontSide,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -4,
    polygonOffsetUnits: -4,
  });
  const m = new THREE.Mesh(geo, mat);
  m.renderOrder = 3;
  m.name = `sticker:${st.id}`;
  return m;
}

/** Nearest solid splint point to a missed click ray, then the outer surface there as seen from the camera. */
function snapToSplint(mesh: THREE.Mesh, camera: THREE.Camera, ndc: THREE.Vector2): { p: THREE.Vector3; n: THREE.Vector3 } | null {
  ensureBvh(mesh);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const bvh = (mesh.geometry as any).boundsTree;
  if (!bvh) return null;
  const rc = new THREE.Raycaster();
  rc.setFromCamera(ndc, camera);
  const inv = mesh.matrixWorld.clone().invert();
  const ray = rc.ray.clone().applyMatrix4(inv); // in mesh mm
  mesh.geometry.computeBoundingBox();
  const box = mesh.geometry.boundingBox!.clone().expandByScalar(SNAP_MM);
  const enter = ray.intersectBox(box, new THREE.Vector3());
  if (!enter) return null;
  const t0 = ray.origin.distanceTo(enter);
  const span = box.getSize(new THREE.Vector3()).length();
  let best: THREE.Vector3 | null = null;
  let bestD = SNAP_MM;
  const q = new THREE.Vector3();
  for (let t = t0; t < t0 + span; t += 1.5) {
    ray.at(t, q);
    const r = bvh.closestPointToPoint(q, {}, 0, bestD);
    if (r && r.distance < bestD) {
      bestD = r.distance;
      best = r.point.clone();
    }
  }
  if (!best) return null;
  // look straight at that point from the camera: the first surface hit is the visible side
  const o = ray.origin.clone();
  const toward = new THREE.Ray(o, best.clone().sub(o).normalize());
  const hit = bvh.raycastFirst(toward, THREE.DoubleSide);
  const p = hit?.point ?? best;
  const n = hit?.face?.normal?.clone() ?? toward.direction.clone().negate();
  if (n.dot(toward.direction) > 0) n.negate();
  return { p, n };
}

export function StickerDecals() {
  useEffect(() => {
    let group: THREE.Group | null = null;
    let parent: THREE.Object3D | null = null;
    let canvas: HTMLCanvasElement | null = null;
    let last = "";

    const sync = () => {
      const eng = engineRef;
      if (!eng) return;
      if (!group) {
        group = new THREE.Group();
        group.name = "sticker-decals";
      }
      // ride on the splint so it follows its visibility and the Rescan carry-over
      if (parent !== eng.splint.object) {
        parent?.remove(group);
        parent = eng.splint.object;
        parent.add(group);
      }
      const list = (useStore.getState().params.stickers ?? []) as StickerLike[];
      const mesh = eng.splint.mesh;
      const key = (mesh?.uuid ?? "") + JSON.stringify(list.map((s) => [s.id, s.design, s.pos_mm, s.size_mm, s.rot_deg]));
      if (key === last) return;
      last = key;
      for (const c of [...group.children]) {
        group.remove(c);
        const m = c as THREE.Mesh;
        m.geometry.dispose();
        (m.material as THREE.Material).dispose();
      }
      if (!mesh) return;
      for (const st of list) {
        const d = decal(st, mesh);
        if (d) group.add(d);
      }
    };

    // after every other click listener (the Viewport's places a direct hit and clears `placing`)
    const onClick = (ev: MouseEvent) => setTimeout(() => onLateClick(ev), 0);
    const onLateClick = (ev: MouseEvent) => {
      const eng = engineRef;
      const s = useStore.getState();
      if (!eng || !s.placing || s.step !== "design" || !eng.splint.mesh) return;
      const r = eng.renderer.domElement.getBoundingClientRect();
      const ndc = new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
      const hit = snapToSplint(eng.splint.mesh, eng.rig.camera, ndc);
      if (hit) session.placeSticker(s.placing, [hit.p.x, hit.p.y, hit.p.z], [hit.n.x, hit.n.y, hit.n.z]);
    };

    const attach = () => {
      const eng = engineRef;
      if (!eng || canvas === eng.renderer.domElement) return;
      canvas?.removeEventListener("click", onClick);
      canvas = eng.renderer.domElement;
      canvas.addEventListener("click", onClick);
    };

    const tick = () => {
      attach();
      sync();
    };
    tick();
    const timer = setInterval(tick, 500); // the engine starts after first paint
    const unsub = useStore.subscribe(sync);
    return () => {
      clearInterval(timer);
      unsub();
      canvas?.removeEventListener("click", onClick);
      parent?.remove(group!);
    };
  }, []);
  return null;
}
