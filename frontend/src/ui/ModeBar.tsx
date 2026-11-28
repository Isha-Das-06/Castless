import { session } from "../app/session";
import { STEPS } from "../app/steps";
import { useStore } from "../state/store";

export function ModeBar() {
  const step = useStore((s) => s.step);
  const setStep = useStore((s) => s.setStep);
  const conn = useStore((s) => s.conn);
  const mode = useStore((s) => s.mode);
  const transport = useStore((s) => s.transport);
  const recorded = transport === "replay" || mode === "replay";
  return (
    <header className="modebar">
      <span className="brand">Castless</span>
      <nav className="tabs" aria-label="Demo steps">
        {STEPS.map((s) => (
          <button
            key={s.id}
            className={`tab ${s.id === step ? "on" : ""}`}
            onClick={() => {
              setStep(s.id);
              void session.ensure(s.id);
            }}
            aria-current={s.id === step}
          >
            <span className="k">{s.key}</span>
            {s.title}
          </button>
        ))}
      </nav>
      <span className={`chip ${recorded ? "rec" : "live"}`} title="D: live / recorded, X: panic replay">
        {transport === "replay" ? "canned" : recorded ? "recorded" : "live"}
      </span>
      <span className={`dot ${conn}`} title={`connection: ${conn}`} aria-label={`connection ${conn}`} />
    </header>
  );
}
