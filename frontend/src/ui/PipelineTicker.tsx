import { Fragment } from "react";

import { TICKER } from "../app/steps";
import { useStore } from "../state/store";

export function PipelineTicker() {
  const ticker = useStore((s) => s.ticker);
  return (
    <footer className="ticker" aria-label="Pipeline">
      <span className="title">Pipeline</span>
      {TICKER.map((stage, i) => (
        <Fragment key={stage}>
          {i > 0 && <span className="arrow" aria-hidden />}
          <span className={`stage ${ticker[stage]}`}>{stage}</span>
        </Fragment>
      ))}
    </footer>
  );
}
