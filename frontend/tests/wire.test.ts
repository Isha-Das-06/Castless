// Cross-language wire round trip: files written by the Python encoder decode identically here.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { decodeCmesh } from "../src/net/cmesh";
import { decodePointFrame } from "../src/net/pointFrame";
import { DEFAULT_PARAMS } from "../src/net/protocol";

const dir = resolve(__dirname, "../../tests/golden/wire");
const buf = (name: string) => {
  const b = readFileSync(resolve(dir, name));
  return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer;
};
const expected = JSON.parse(readFileSync(resolve(dir, "expected.json"), "utf8"));

describe("cmesh", () => {
  it("decodes the Python fixture", () => {
    const m = decodeCmesh(buf("sample.cmesh"));
    const e = expected.cmesh;
    expect([m.nv, m.nf, m.kind, m.id, m.reqId]).toEqual([e.nv, e.nf, e.kind, e.id, e.req_id]);
    expect(Array.from(m.positions.subarray(0, 3))).toEqual(e.V0.map(Math.fround));
    expect(Array.from(m.positions.subarray(m.nv * 3 - 3))).toEqual(e.Vlast.map(Math.fround));
    expect(Array.from(m.indices.subarray(0, 3))).toEqual(e.F0);
    const sum = m.attrs.gap_mm.data.reduce((a, b) => a + b, 0);
    expect(sum).toBeCloseTo(e.gap_sum, 3);
    expect(m.attrs.flat_uv.comps).toBe(2);
    expect(Array.from(m.attrs.flat_uv.data.subarray(10, 12))).toEqual(e.uv5.map(Math.fround));
  });

  it("rejects bad input", () => {
    expect(() => decodeCmesh(new ArrayBuffer(16))).toThrow();
    const good = buf("sample.cmesh");
    const longer = new Uint8Array(good.byteLength + 4);
    longer.set(new Uint8Array(good));
    expect(() => decodeCmesh(longer.buffer)).toThrow(/trailing/);
  });
});

describe("point frame", () => {
  it("decodes the Python fixture", () => {
    const f = decodePointFrame(buf("sample.pf"));
    const e = expected.pf;
    expect([f.count, f.seq, f.scanNo, f.flags]).toEqual([e.count, e.seq, e.scan_no, e.flags]);
    expect(Array.from(f.xyz.subarray(0, 3))).toEqual(e.xyz0.map(Math.fround));
    expect(Array.from(f.xyz.subarray(2997, 3000))).toEqual(e.xyz999.map(Math.fround));
    expect(f.obs.reduce((a, b) => a + b, 0)).toBe(e.obs_sum);
  });

  it("rejects a truncated frame", () => {
    const b = buf("sample.pf").slice(0, 100);
    expect(() => decodePointFrame(b)).toThrow();
  });
});

describe("contract", () => {
  it("DEFAULT_PARAMS mirrors castless DesignParams defaults", () => {
    expect(DEFAULT_PARAMS).toEqual(expected.default_params);
  });
});
