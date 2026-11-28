import * as THREE from "three";

import { lutData, SCALES, type HeatKind } from "./colormaps";

/**
 * MeshStandardMaterial with three extras injected via onBeforeCompile:
 *  - a per-vertex scalar ``aValue`` coloured through a LUT (heatmap) with 1 mm contour lines;
 *  - the "grow" reveal: fragments beyond ``uGrow`` along the arm axis are discarded, with an
 *    emissive band at the front and a small outward offset that settles;
 *  - ``uOpacity`` for crossfades.
 */
export interface HeatUniforms {
  uLut: { value: THREE.DataTexture };
  uRange: { value: THREE.Vector2 };
  uHeat: { value: number };
  uContours: { value: number };
  uGrow: { value: number };
  uGrowOn: { value: number };
  uSettle: { value: number };
  uBand: { value: THREE.Color };
  uPrint: { value: number }; // 1: reveal bottom-to-top along +y (the "print" sweep), 0: along the arm
}

export function makeLut(kind: HeatKind): { tex: THREE.DataTexture; min: number; max: number } {
  const { data, min, max } = lutData(kind);
  const tex = new THREE.DataTexture(data, data.length / 4, 1, THREE.RGBAFormat);
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return { tex, min, max };
}

export function createHeatmapMaterial(opts: { color: string; opacity?: number; kind?: HeatKind }): {
  material: THREE.MeshStandardMaterial;
  uniforms: HeatUniforms;
  setKind(kind: HeatKind): void;
} {
  const lut = makeLut(opts.kind ?? "gap");
  const uniforms: HeatUniforms = {
    uLut: { value: lut.tex },
    uRange: { value: new THREE.Vector2(lut.min, lut.max) },
    uHeat: { value: 0 },
    uContours: { value: SCALES[opts.kind ?? "gap"].contours ? 1 : 0 },
    uGrow: { value: 1e6 },
    uGrowOn: { value: 0 },
    uSettle: { value: 1 },
    uBand: { value: new THREE.Color("#F4F1EA") },
    uPrint: { value: 0 },
  };
  const material = new THREE.MeshStandardMaterial({
    color: opts.color,
    roughness: 0.62,
    metalness: 0.0,
    transparent: (opts.opacity ?? 1) < 1,
    opacity: opts.opacity ?? 1,
    side: THREE.DoubleSide,
  });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        `#include <common>
         attribute float aValue;
         uniform float uSettle;
         uniform float uPrint;
         varying float vValue;
         varying float vAxis;`,
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
         vValue = aValue;
         vAxis = mix(position.z, position.y, uPrint);
         transformed += normal * mix(3.0, 0.0, uSettle);`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
         uniform sampler2D uLut;
         uniform vec2 uRange;
         uniform float uHeat;
         uniform float uContours;
         uniform float uGrow;
         uniform float uGrowOn;
         uniform vec3 uBand;
         uniform float uPrint;
         varying float vValue;
         varying float vAxis;`,
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
         if (uGrowOn > 0.5 && uPrint < 0.5 && vAxis < uGrow) discard;
         if (uGrowOn > 0.5 && uPrint > 0.5 && vAxis > uGrow) discard;
         if (uHeat > 0.5) {
           float t = clamp((vValue - uRange.x) / (uRange.y - uRange.x), 0.0, 1.0);
           vec3 heat = texture2D(uLut, vec2(t, 0.5)).rgb;
           if (uContours > 0.5) {
             float w = fwidth(vValue);
             float f = abs(fract(vValue + 0.5) - 0.5) / max(w, 1e-4);
             heat = mix(heat * 0.45, heat, clamp(f - 0.5, 0.0, 1.0));
           }
           diffuseColor.rgb = heat;
         }`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
         if (uGrowOn > 0.5 && uPrint < 0.5) {
           float band = 1.0 - smoothstep(0.0, 6.0, vAxis - uGrow);
           totalEmissiveRadiance += uBand * band * 0.8;
         }
         if (uGrowOn > 0.5 && uPrint > 0.5) {
           // a hot nozzle line at the top edge, cooling over the last few millimetres
           float d = uGrow - vAxis;
           totalEmissiveRadiance += uBand * (1.0 - smoothstep(0.0, 1.2, d)) * 2.2;
           totalEmissiveRadiance += uBand * (1.0 - smoothstep(0.0, 7.0, d)) * 0.35;
         }`,
      );
  };
  // one program per distinct material setup
  material.customProgramCacheKey = () => "castless-heat";
  return {
    material,
    uniforms,
    setKind(kind: HeatKind) {
      const l = makeLut(kind);
      uniforms.uLut.value.dispose();
      uniforms.uLut.value = l.tex;
      uniforms.uRange.value.set(l.min, l.max);
      uniforms.uContours.value = SCALES[kind].contours ? 1 : 0;
    },
  };
}
