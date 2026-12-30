import { BarChart3, BookOpenText, Clock3, PanelLeftClose, Plus, Settings2 } from "lucide-react";
import type { HistoryEntry } from "../types";
import { Mark } from "./icons";

type Props = {
  history: HistoryEntry[];
  activeId?: string;
  open: boolean;
  onClose: () => void;
  onNew: () => void;
  onSelect: (entry: HistoryEntry) => void;
  onDictionary: () => void;
};

export function Sidebar({ history, activeId, open, onClose, onNew, onSelect, onDictionary }: Props) {
  return (
    <>
      <button className={`sidebar-scrim ${open ? "visible" : ""}`} onClick={onClose} aria-label="Close navigation" />
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand-row">
          <div className="brand-lockup">
            <Mark />
            <div><strong>PRISM</strong><span>Network intelligence</span></div>
          </div>
          <button className="icon-button mobile-only" onClick={onClose} aria-label="Close sidebar"><PanelLeftClose /></button>
        </div>

        <button className="new-analysis" onClick={onNew}><Plus /> Start new briefing</button>

        <nav className="primary-nav" aria-label="Primary navigation">
          <button className="nav-item active"><BarChart3 /> Intelligence desk <i>01</i></button>
          <button className="nav-item"><Clock3 /> Recent briefings <span>{history.length}</span></button>
          <button className="nav-item" onClick={onDictionary}><BookOpenText /> KPI dictionary</button>
        </nav>

        <div className="history-block">
          <p className="eyebrow">BRIEFING HISTORY</p>
          <div className="history-list">
            {history.length === 0 && <p className="empty-history">Completed leadership briefings will appear here.</p>}
            {history.slice(0, 8).map((entry) => (
              <button key={entry.id} title={entry.question} className={`history-item ${activeId === entry.id ? "selected" : ""}`} onClick={() => onSelect(entry)}>
                <span>{entry.question}</span>
                <small>{entry.createdAt}</small>
              </button>
            ))}
          </div>
        </div>

        <div className="sidebar-footer">
          <button className="nav-item"><Settings2 /> Settings</button>
          <div className="user-card"><div className="avatar">AF</div><div><strong>Executive workspace</strong><span>Enterprise data online</span></div><i /></div>
        </div>
      </aside>
    </>
  );
}
