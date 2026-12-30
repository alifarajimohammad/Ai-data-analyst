import { Activity, ArrowUpRight, BarChart3, BookOpenText, Database, Menu, PhoneOff, Radio, ShieldCheck, Sparkles, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { KpiDictionary } from "../app/components/kpi-dictionary";
import { LoadingState } from "../app/components/loading-state";
import { QuestionBox } from "../app/components/question-box";
import { ResultView } from "../app/components/result-view";
import { Sidebar } from "../app/components/sidebar";
import { DeepDive } from "../app/components/deep-dive";
import { NetworkOverview } from "../app/components/network-overview";
import type { AnalysisResult, AnswerMode, ConversationTurn, HistoryEntry } from "../app/types";

function storedMode(): AnswerMode {
  try {
    const saved = localStorage.getItem("prism-mode");
    if (saved === "quick" || saved === "standard" || saved === "deep") return saved;
  } catch { /* storage blocked: use the default */ }
  return "quick";
}

const prompts = [
  { label: "Root-cause diagnosis", question: "Which 4G sectors in Tehran have the worst download throughput, and why?", icon: Activity },
  { label: "Voice quality", question: "In 3G, which cells in Esfahan have the highest voice call drop rate?", icon: PhoneOff },
  { label: "Network inventory", question: "تعداد سلول‌های تهران به تفکیک باند", icon: BarChart3 },
  { label: "Vendor footprint", question: "Which vendors serve Fars?", icon: Zap },
];

function createId() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export default function App() {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [activeId, setActiveId] = useState<string>();
  const [previousIntent, setPreviousIntent] = useState<AnalysisResult["intent"] | null>(null);
  const [clarificationContext, setClarificationContext] = useState("");
  const [sessionId] = useState(createId);
  const [mode, setMode] = useState<AnswerMode>(storedMode);
  const [runningMode, setRunningMode] = useState<AnswerMode>(mode);
  const [dictionaryOpen, setDictionaryOpen] = useState(false);

  function changeMode(next: AnswerMode) {
    setMode(next);
    try { localStorage.setItem("prism-mode", next); } catch { /* per-viewer convenience only */ }
  }

  const latestRef = useRef<HTMLElement>(null);

  useEffect(() => {
    try { setHistory(JSON.parse(localStorage.getItem("prism-history") || "[]")); }
    catch { setHistory([]); }
    // Shareable links: /?q=<question> opens the app and runs that question
    const shared = new URLSearchParams(window.location.search).get("q");
    if (shared) { setQuestion(shared); analyze(shared); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Bring each new answer into view without making the user scroll for it.
  useEffect(() => {
    if (turns.length > 1) latestRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [turns.length]);

  async function analyze(questionOverride?: string, fromClarification = false, modeOverride?: AnswerMode) {
    const cleanQuestion = (questionOverride ?? question).trim();
    if (!cleanQuestion || loading) return;
    const answerMode = modeOverride ?? mode;
    setLoading(true);
    setRunningMode(answerMode);
    setError("");
    setResult(null);
    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: clarificationContext && questionOverride && fromClarification
            ? `${clarificationContext}. ${cleanQuestion}`
            : cleanQuestion,
          session_id: sessionId,
          previous_intent: previousIntent,
          mode: answerMode,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "The intelligence service is unavailable.");
      const entry: HistoryEntry = {
        id: createId(), question: cleanQuestion,
        createdAt: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        result: payload,
      };
      const next = [entry, ...history].slice(0, 12);
      setResult(payload);
      setTurns((current) => [...current, { id: entry.id, question: cleanQuestion, result: payload }]);
      setQuestion(cleanQuestion);
      if (payload.clarification) setClarificationContext(clarificationContext || question);
      else {
        setPreviousIntent(payload.intent);
        setClarificationContext("");
      }
      setHistory(next);
      setActiveId(entry.id);
      localStorage.setItem("prism-history", JSON.stringify(next));
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Something went wrong.");
    } finally { setLoading(false); }
  }

  // Newest answer sits under the question box; earlier turns follow, newest first.
  const latestTurn = turns.length ? turns[turns.length - 1] : null;
  const earlierTurns = turns.slice(0, -1).map((turn, index) => ({ turn, index })).reverse();

  function renderTurn(turn: ConversationTurn, index: number) {
    return (
      <div className="conversation-turn" key={turn.id}>
        <div className="user-message"><span>YOU / {String(index + 1).padStart(2, "0")}</span><p dir="auto">{turn.question}</p></div>
        <ResultView result={turn.result} question={turn.question} onClarify={(value) => analyze(value, true)} onAsk={(value) => { setQuestion(value); analyze(value); }} onDeepen={loading ? undefined : () => { setQuestion(turn.question); analyze(turn.question, false, "deep"); }} />
      </div>
    );
  }

  function reset() {
    setQuestion(""); setResult(null); setTurns([]); setError(""); setActiveId(undefined); setPreviousIntent(null); setClarificationContext(""); setSidebarOpen(false);
  }

  function openEntry(entry: HistoryEntry) {
    setQuestion(entry.question); setResult(entry.result); setTurns([{ id: entry.id, question: entry.question, result: entry.result }]); setPreviousIntent(entry.result.intent); setClarificationContext(""); setActiveId(entry.id); setSidebarOpen(false);
  }

  return (
    <main className="app-shell">
      <Sidebar history={history} activeId={activeId} open={sidebarOpen} onClose={() => setSidebarOpen(false)} onNew={reset} onSelect={openEntry} onDictionary={() => { setDictionaryOpen(true); setSidebarOpen(false); }} />
      <KpiDictionary open={dictionaryOpen} onClose={() => setDictionaryOpen(false)} onAsk={(name) => { setDictionaryOpen(false); setQuestion(`${name} `); }} />
      <div className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="Open navigation"><Menu /></button>
            <div className="breadcrumb"><span>EXECUTIVE INTELLIGENCE</span><i />NETWORK PERFORMANCE</div>
          </div>
          <div className="topbar-right">
            <button className="dictionary-button" onClick={() => setDictionaryOpen(true)}><BookOpenText /> KPI dictionary</button>
            <div className="system-status"><span /><ShieldCheck /> Live data connection</div>
          </div>
        </header>

        <div className="content-column">
          {!result && !loading && (
            <section className="hero">
              <div className="hero-glow" />
              <div className="hero-copy">
                <div className="hero-badge"><Sparkles /> DECISION INTELLIGENCE / 01</div>
                <h1>See the network.<br /><em>Decide with clarity.</em></h1>
                <p>Turn operational complexity into concise, defensible answers for the decisions that matter now.</p>
                <div className="trust-strip"><span><Database /> Grounded in live SQL</span><span><ShieldCheck /> Fully traceable</span><span><Zap /> Built for speed</span></div>
              </div>
              <aside className="executive-pulse">
                <div className="pulse-top"><span>ANALYSIS STATUS</span><i><Radio /> LIVE</i></div>
                <div className="pulse-number"><strong>01</strong><span>question<br />to decision</span></div>
                <div className="pulse-rule"><span /><i /></div>
                <dl className="pulse-metrics"><div><dt>Sources</dt><dd>Verified</dd></div><div><dt>Language</dt><dd>EN / FA</dd></div><div><dt>Evidence</dt><dd>Attached</dd></div></dl>
                <div className="pulse-caption">Every conclusion remains connected to its query, source rows, and report.</div>
              </aside>
            </section>
          )}

          <div className={result || loading ? "question-docked" : "question-hero"}><QuestionBox value={question} loading={loading} mode={mode} onModeChange={changeMode} onChange={setQuestion} onSubmit={() => analyze()} /></div>

          {!result && !loading && <NetworkOverview onAsk={(value) => { setQuestion(value); analyze(value); }} />}

          {!result && !loading && (
            <section className="prompt-deck">
              <div className="deck-heading"><div><span>START WITH A LEADERSHIP QUESTION</span><strong>Four ways into the data</strong></div><p>Explore performance, rankings, trends, and operational drivers.</p></div>
              <div className="prompt-grid">{prompts.map(({ label, question: prompt, icon: Icon }, index) => <button key={prompt} onClick={() => setQuestion(prompt)}><div><Icon /><span>0{index + 1}</span></div><small>{label}</small><strong>{prompt}</strong><ArrowUpRight /></button>)}</div>
            </section>
          )}

          {loading && <LoadingState mode={runningMode} />}
          {error && <div className="service-error"><strong>Intelligence service unavailable</strong><p>{error}</p><button onClick={() => analyze()}>Retry analysis</button></div>}
          {latestTurn && (
            <section className="conversation-thread" ref={latestRef}>
              {renderTurn(latestTurn, turns.length - 1)}
              {result && !result.clarification && !(result.insight && "headline" in result.insight && result.insight.headline) && (
                <DeepDive questions={result.follow_ups ?? []} rtl={result.language === "fa"} onSelect={(value) => { setQuestion(value); analyze(value); }} />
              )}
            </section>
          )}
          {earlierTurns.length > 0 && (
            <section className="conversation-history" aria-label="Earlier in this conversation">
              <div className="history-divider"><span>EARLIER IN THIS CONVERSATION / {String(earlierTurns.length).padStart(2, "0")}</span></div>
              <div className="conversation-thread">{earlierTurns.map(({ turn, index }) => renderTurn(turn, index))}</div>
            </section>
          )}
        </div>
        <footer className="page-footer"><span>PRISM / NETWORK INTELLIGENCE</span><span>Evidence before assumption.</span></footer>
      </div>
    </main>
  );
}
