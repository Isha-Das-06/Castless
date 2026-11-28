// Point frame decoder (castless/core/wire.py), little-endian, 24-byte header:
//   u8 type=1 | u8 flags | u16 scan_no | u32 seq | u32 count | f32[3] origin_mm
//   | int16[count*3] xyz mm relative to origin | u8[count] observation count
// Each frame is a full snapshot, never a delta.

export interface PointFrame {
  flags: number;
  scanNo: number;
  seq: number;
  count: number;
  origin: [number, number, number];
  xyz: Float32Array; // absolute mm
  obs: Uint8Array;
}

export const HEADER_BYTES = 24;

export function decodePointFrame(buf: ArrayBuffer): PointFrame {
  const dv = new DataView(buf);
  const type = dv.getUint8(0);
  if (type !== 1) throw new Error(`not a point frame (type ${type})`);
  const flags = dv.getUint8(1);
  const scanNo = dv.getUint16(2, true);
  const seq = dv.getUint32(4, true);
  const count = dv.getUint32(8, true);
  const origin: [number, number, number] = [dv.getFloat32(12, true), dv.getFloat32(16, true), dv.getFloat32(20, true)];
  const need = HEADER_BYTES + count * 7;
  if (buf.byteLength !== need) throw new Error(`point frame length ${buf.byteLength} != ${need}`);
  const rel = new Int16Array(buf, HEADER_BYTES, count * 3);
  const xyz = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    xyz[i * 3] = rel[i * 3] + origin[0];
    xyz[i * 3 + 1] = rel[i * 3 + 1] + origin[1];
    xyz[i * 3 + 2] = rel[i * 3 + 2] + origin[2];
  }
  const obs = new Uint8Array(buf, HEADER_BYTES + count * 6, count);
  return { flags, scanNo, seq, count, origin, xyz, obs };
}
