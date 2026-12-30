import { ArrowRight, GitBranch, Layers3, Search } from "lucide-react";

const icons = [Search, Layers3, GitBranch];

// Next questions come from the answer itself (same places, KPI and technology), not a fixed list.
export function DeepDive({ questions, rtl, onSelect }: { questions: string[]; rtl: boolean; onSelect: (prompt: string) => void }) {
  if (!questions.length) return null;
  return (
    <aside className="deep-dive-panel" dir={rtl ? "rtl" : "ltr"}>
      <div><p className="eyebrow">GUIDED INVESTIGATION</p><h3>{rtl ? "سوال‌های بعدی درباره همین موضوع" : "Continue on this topic"}</h3><p>{rtl ? "هر سوال، مکان‌ها و KPI همین پاسخ را ادامه می‌دهد." : "Each question keeps the places and KPI of this answer."}</p></div>
      <div className="deep-dive-steps">{questions.map((prompt, index) => {
        const Icon = icons[index % icons.length];
        return <button key={prompt} onClick={() => onSelect(prompt)}><span><Icon />0{index + 1}</span><strong dir="auto">{prompt}</strong><ArrowRight /></button>;
      })}</div>
    </aside>
  );
}
