import { useEffect, type ReactElement } from "react";

import { useStore } from "../state/store";
import { FitStep } from "../steps/FitStep";
import { ArStep } from "../steps/ArStep";
import { OutputsStep } from "../steps/OutputsStep";
import { DesignStep } from "../steps/DesignStep";
import { TimelineStep } from "../steps/TimelineStep";
import { RescanStep } from "../steps/RescanStep";
import { ReadyStep } from "../steps/ReadyStep";
import { ScanStep } from "../steps/ScanStep";
import { SplintStep } from "../steps/SplintStep";
import { ModeBar } from "../ui/ModeBar";
import { HandCursor } from "../hands/HandCursor";
import { PipelineTicker } from "../ui/PipelineTicker";
import { installKeyboard } from "./keyboard";
import { session } from "./session";
import { STEPS, type StepId } from "./steps";
import { Viewport } from "./Viewport";

export const PANELS: Record<StepId, () => ReactElement> = {
  ready: ReadyStep,
  scan: ScanStep,
  splint: SplintStep,
  fit: FitStep,
  design: DesignStep,
  rescan: RescanStep,
  timeline: TimelineStep,
  ar: ArStep,
  outputs: OutputsStep,
};

export function App() {
  const step = useStore((s) => s.step);
  useEffect(() => {
    session.start();
    const off = installKeyboard();
    return () => {
      off();
      session.transport?.close();
    };
  }, []);
  const Panel = PANELS[step];
  const register = STEPS.find((s) => s.id === step)?.register ?? "clinic";
  return (
    <div className="app">
      <ModeBar />
      <Viewport />
      <aside className={`panel ${register === "sticker" ? "sticker" : ""}`} aria-label={`${step} panel`}>
        <Panel />
      </aside>
      <PipelineTicker />
      <HandCursor />
    </div>
  );
}
