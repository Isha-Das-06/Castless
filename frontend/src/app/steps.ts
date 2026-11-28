// The nine demo steps. Each declares the artifacts it needs so it can be entered cold:
// anything missing is filled from the demo bundle (decision 1.6).

export type StepId = "ready" | "scan" | "splint" | "fit" | "design" | "rescan" | "timeline" | "ar" | "outputs";

export type Artifact = "skin" | "landmarks" | "design" | "finalDesign" | "compare" | "timeline" | "outputs";

export interface StepDef {
  id: StepId;
  key: string; // number key
  title: string;
  requires: Artifact[];
  register: "clinic" | "sticker";
}

export const STEPS: StepDef[] = [
  { id: "ready", key: "1", title: "Ready", requires: [], register: "clinic" },
  { id: "scan", key: "2", title: "Scan", requires: [], register: "clinic" },
  { id: "splint", key: "3", title: "Splint", requires: ["skin", "landmarks", "design"], register: "clinic" },
  { id: "fit", key: "4", title: "Fit", requires: ["skin", "design"], register: "clinic" },
  { id: "design", key: "5", title: "Design", requires: ["skin", "design"], register: "sticker" },
  { id: "rescan", key: "6", title: "Rescan", requires: ["skin", "design", "compare"], register: "clinic" },
  { id: "timeline", key: "7", title: "Timeline", requires: ["timeline"], register: "clinic" },
  { id: "ar", key: "8", title: "AR", requires: ["finalDesign"], register: "clinic" },
  { id: "outputs", key: "9", title: "Outputs", requires: ["finalDesign", "outputs"], register: "clinic" },
];

export const TICKER = ["Scan", "Fuse", "Landmarks", "Shell", "Check", "Rescan", "Output"] as const;
export type TickerStage = (typeof TICKER)[number];

export function stepIndex(id: StepId): number {
  return STEPS.findIndex((s) => s.id === id);
}

export function nextStep(id: StepId, dir: 1 | -1): StepId {
  const i = Math.min(Math.max(stepIndex(id) + dir, 0), STEPS.length - 1);
  return STEPS[i].id;
}

export function stepByKey(key: string): StepId | null {
  return STEPS.find((s) => s.key === key)?.id ?? null;
}

/** Which artifacts a step needs that are not present yet. */
export function missingArtifacts(id: StepId, have: Partial<Record<Artifact, boolean>>): Artifact[] {
  const def = STEPS.find((s) => s.id === id);
  if (!def) return [];
  return def.requires.filter((a) => !have[a]);
}
