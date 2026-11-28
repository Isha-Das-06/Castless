// .cmesh decoder (castless/core/wire.py). Little-endian; the payload starts 4-byte aligned.
//   "CMSH" | u32 header_len | JSON header | f32 V[nv*3] | u32 F[nf*3] | attrs (f32 nv*comps each)

export interface CMeshAttr {
  name: string;
  comps: number;
  data: Float32Array;
}

export interface CMesh {
  kind: string;
  id: string;
  reqId: number | null;
  positions: Float32Array; // mm, ArmFrame
  indices: Uint32Array;
  attrs: Record<string, CMeshAttr>;
  nv: number;
  nf: number;
}

const MAGIC = "CMSH";

export function decodeCmesh(buf: ArrayBuffer): CMesh {
  const dv = new DataView(buf);
  const magic = String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3));
  if (magic !== MAGIC) throw new Error("bad cmesh magic");
  const hlen = dv.getUint32(4, true);
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, hlen)));
  let off = 8 + hlen;
  if (off % 4 !== 0) throw new Error("cmesh payload not aligned");
  const nv = header.nv as number;
  const nf = header.nf as number;
  const positions = new Float32Array(buf, off, nv * 3);
  off += nv * 12;
  const indices = new Uint32Array(buf, off, nf * 3);
  off += nf * 12;
  const attrs: Record<string, CMeshAttr> = {};
  for (const a of header.attrs as { name: string; comps: number }[]) {
    const n = nv * a.comps;
    attrs[a.name] = { name: a.name, comps: a.comps, data: new Float32Array(buf, off, n) };
    off += n * 4;
  }
  if (off !== buf.byteLength) throw new Error(`cmesh trailing bytes: ${off} of ${buf.byteLength}`);
  return { kind: header.kind, id: header.id, reqId: header.req_id ?? null, positions, indices, attrs, nv, nf };
}

export async function fetchCmesh(url: string, signal?: AbortSignal): Promise<CMesh> {
  const r = await fetch(url, { signal });
  if (!r.ok) throw new Error(`GET ${url}: ${r.status}`);
  return decodeCmesh(await r.arrayBuffer());
}
