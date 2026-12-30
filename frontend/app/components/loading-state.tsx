import { Check, CircleDot, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";
import type { AnswerMode } from "../types";

// Stages are shown by elapsed time: the API answers in one response, so this is a guide,
// not a live trace. Each answer mode has its own typical duration.
const profiles: Record<AnswerMode, { total: number; text: string; steps: Array<{ label: string; until: number }> }> = {
  quick: {
    total: 15,
    text: "Quick mode: one query and a short answer, checked by the number rules.",
    steps: [
      { label: "Finding the KPI and table", until: 2 },
      { label: "Querying the network data", until: 9 },
      { label: "Writing the answer", until: Infinity },
    ],
  },
  standard: {
    total: 35,
    text: "Standard mode: findings with an expert interpretation, reviewed before you see them.",
    steps: [
      { label: "Understanding the question", until: 2 },
      { label: "Selecting KPIs, tables and vendors", until: 6 },
      { label: "Querying the network data", until: 22 },
      { label: "Writing and verifying the brief", until: Infinity },
    ],
  },
  deep: {
    total: 90,
    text: "Deep analysis: the main KPI plus its drivers (load, quality, availability, mobility), then causes ranked as hypotheses. This usually takes one to two minutes.",
    steps: [
      { label: "Understanding the question", until: 2 },
      { label: "Selecting KPIs and diagnostic companions", until: 8 },
      { label: "Querying the KPI and its drivers", until: 50 },
      { label: "Diagnosing causes and verifying numbers", until: Infinity },
    ],
  },
};

export function LoadingState({ mode = "standard" }: { mode?: AnswerMode }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = window.setInterval(() => setSeconds((Date.now() - started) / 1000), 250);
    return () => window.clearInterval(timer);
  }, []);
  const profile = profiles[mode];
  const active = profile.steps.findIndex((step) => seconds < step.until);

  return (
    <section className="loading-panel" aria-live="polite">
      <div className="loading-orbit"><LoaderCircle /></div>
      <div>
        <p className="eyebrow">INTELLIGENCE ENGINE ACTIVE · {mode.toUpperCase()} · {seconds.toFixed(0)}s</p>
        <h2>Building your decision brief</h2>
        <p>{profile.text}</p>
        <div className="loading-progress"><span style={{ width: `${Math.min(96, (seconds / profile.total) * 100)}%` }} /></div>
      </div>
      <div className="pipeline-steps">
        {profile.steps.map((step, index) => (
          <span key={step.label} className={index < active ? "passed" : index === active ? "active" : ""}>
            {index < active ? <Check /> : <CircleDot />}{step.label}
          </span>
        ))}
      </div>
    </section>
  );
}
