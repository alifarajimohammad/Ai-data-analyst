import { ArrowUp, Command, DatabaseZap, Gauge, Microscope, Zap } from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useRef } from "react";
import { getTextDirection } from "../lib/language";
import type { AnswerMode } from "../types";

type Props = {
  value: string;
  loading: boolean;
  mode: AnswerMode;
  onModeChange: (mode: AnswerMode) => void;
  onChange: (value: string) => void;
  onSubmit: () => void;
};

export const MODES: Array<{ id: AnswerMode; label: string; hint: string; icon: typeof Zap }> = [
  { id: "quick", label: "Quick", hint: "The number now: one query, short answer (~5-15 s)", icon: Zap },
  { id: "standard", label: "Standard", hint: "Findings + expert interpretation, verified by review (~15-30 s)", icon: Gauge },
  { id: "deep", label: "Deep analysis", hint: "Root cause: drivers (load, quality, availability), hypotheses, caveats (~40-90 s)", icon: Microscope },
];

const MAX_INPUT_HEIGHT = 240; // px; longer questions scroll inside the box

export function QuestionBox({ value, loading, mode, onModeChange, onChange, onSubmit }: Props) {
  const direction = getTextDirection(value);
  const input = useRef<HTMLTextAreaElement>(null);

  // grow with the question so long questions stay fully visible
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_INPUT_HEIGHT)}px`;
    el.style.overflowY = el.scrollHeight > MAX_INPUT_HEIGHT ? "auto" : "hidden";
  }, [value]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (value.trim() && !loading) onSubmit();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (value.trim() && !loading) onSubmit();
    }
  }

  return (
    <form className="question-box" onSubmit={submit}>
      <div className="question-meta"><DatabaseZap /> <span>Ask the network intelligence layer</span><i>EN / FA</i></div>
      <textarea
        ref={input}
        className={`question-input question-input-${direction}`}
        dir={direction}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Ask a question about network performance..."
        rows={2}
        disabled={loading}
      />
      <div className="question-footer">
        <div className="mode-switch" role="radiogroup" aria-label="Answer mode">
          {MODES.map(({ id, label, hint, icon: Icon }) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={mode === id}
              className={mode === id ? "active" : ""}
              title={hint}
              onClick={() => onModeChange(id)}
            >
              <Icon />{label}
            </button>
          ))}
        </div>
        <span className="shortcut"><Command /> Enter to analyze <i>Shift + Enter for a new line</i></span>
        <button className="run-button" disabled={!value.trim() || loading} aria-label="Run analysis">
          {loading ? <span className="spinner" /> : <ArrowUp />}
        </button>
      </div>
    </form>
  );
}
