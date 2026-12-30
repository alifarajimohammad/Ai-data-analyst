import { Mail, Send, X } from "lucide-react";
import { FormEvent, useState } from "react";

type Props = { question: string; report: string; attachments: string[] };

export function EmailReport({ question, report, attachments }: Props) {
  const [open, setOpen] = useState(false);
  const [recipient, setRecipient] = useState("");
  const [status, setStatus] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSending(true); setStatus("");
    try {
      const response = await fetch("/api/email/send-report", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ recipient, subject: `AI Data Analyst: ${question}`, message: report, attachments }) });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "Email delivery failed.");
      setStatus("Report sent successfully.");
    } catch (error) { setStatus(error instanceof Error ? error.message : "Email delivery failed."); }
    finally { setSending(false); }
  }

  return <div className="email-report"><button onClick={() => setOpen(true)}><Mail /> Email report</button>{open && <div className="email-dialog-backdrop"><form className="email-dialog" onSubmit={submit}><button type="button" className="email-close" onClick={() => setOpen(false)} aria-label="Close"><X /></button><p className="eyebrow">SECURE DELIVERY</p><h3>Send this briefing</h3><p>Attach the generated Excel report and PNG charts to an approved recipient.</p><label>Recipient email<input type="email" required value={recipient} onChange={(event) => setRecipient(event.target.value)} placeholder="name@company.com" /></label><div className="email-attachments"><span>{attachments.length}</span> generated files attached</div>{status && <div className="email-status">{status}</div>}<button className="email-submit" disabled={sending}><Send />{sending ? "Sending..." : "Send report"}</button></form></div>}</div>;
}
