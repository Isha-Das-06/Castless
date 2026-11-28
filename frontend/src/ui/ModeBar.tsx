import { session } from "../app/session";
import { STEPS } from "../app/steps";
import { useStore } from "../state/store";

/** Mark: a forearm section inside a shell, the product in one glyph. */
function Mark() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden>
      <path d="M3 15a9 9 0 0 1 18 0" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
      <ellipse cx="12" cy="15" rx="5" ry="4" fill="currentColor" opacity="0.45" />
      <path d="M3 19h18" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" opacity="0.6" />
    </svg>
  );
}

const CONN_LABEL: Record<string, string> = { open: "Connected", connecting: "Connecting", closed: "Offline" };

export function ModeBar() {
  const step = useStore((s) => s.step);
  const setStep = useStore((s) => s.setStep);
  const conn = useStore((s) => s.conn);
  const mode = useStore((s) => s.mode);
  const transport = useStore((s) => s.transport);
  const recorded = transport === "replay" || mode === "replay";
  return (
    <header className="modebar">
      <a className="brand" href="/landing/" title="About Castless" style={{ color: "inherit", textDecoration: "none" }}>
        <Mark />
        Castless
        <small>Splint workstation</small>
      </a>
      <nav className="tabs" aria-label="Workflow steps">
        {STEPS.map((s) => (
          <button
            key={s.id}
            className={`tab ${s.id === step ? "on" : ""}`}
            onClick={() => {
              setStep(s.id);
              void session.ensure(s.id);
            }}
            aria-current={s.id === step ? "step" : undefined}
          >
            <span className="k">{s.key.padStart(2, "0")}</span>
            {s.title}
          </button>
        ))}
      </nav>
      <div className="status-group">
        <span className={`chip ${recorded ? "rec" : "live"}`} title="D: live / recorded, X: panic replay">
          {transport === "replay" ? "canned" : recorded ? "recorded" : "live"}
        </span>
        <span className="conn" title={`connection: ${conn}`}>
          <span className={`dot ${conn}`} aria-hidden />
          {CONN_LABEL[conn] ?? conn}
        </span>
      </div>
    </header>
  );
}
