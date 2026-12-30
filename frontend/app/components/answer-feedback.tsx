import { ThumbsDown, ThumbsUp } from "lucide-react";
import { FormEvent, useState } from "react";

// 👍 saves the question + SQL as a verified example (guides similar questions); 👎 needs a comment and
// becomes a candidate rule the owner reviews. Nothing is learned from 👎 automatically.
export function AnswerFeedback({ answerId, rtl }: { answerId: string; rtl: boolean }) {
  const [vote, setVote] = useState<"" | "up" | "down">("");
  const [asking, setAsking] = useState(false);
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState("");

  async function send(value: "up" | "down", text = "") {
    setStatus("");
    try {
      const response = await fetch("/api/feedback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ answer_id: answerId, vote: value, comment: text }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail ?? "Feedback was not saved.");
      setVote(value);
      setAsking(false);
      setStatus(value === "up"
        ? (rtl ? "ذخیره شد: این پاسخ برای پرسش‌های مشابه راهنما خواهد بود." : "Saved as a verified example for similar questions.")
        : (rtl ? "ثبت شد برای بازبینی." : "Recorded for review."));
    } catch (error) { setStatus(error instanceof Error ? error.message : "Feedback was not saved."); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (comment.trim()) void send("down", comment);
  }

  return (
    <div className="answer-feedback" dir={rtl ? "rtl" : "ltr"}>
      <span>{rtl ? "این پاسخ درست بود؟" : "Was this answer right?"}</span>
      <button className={vote === "up" ? "active" : ""} disabled={vote !== ""} onClick={() => void send("up")} aria-label="Correct"><ThumbsUp /></button>
      <button className={vote === "down" ? "active" : ""} disabled={vote !== ""} onClick={() => setAsking(true)} aria-label="Wrong"><ThumbsDown /></button>
      {asking && vote === "" && (
        <form onSubmit={submit}>
          <input autoFocus value={comment} onChange={(event) => setComment(event.target.value)} placeholder={rtl ? "چه چیزی اشتباه بود؟" : "What was wrong?"} />
          <button type="submit" disabled={!comment.trim()}>{rtl ? "ارسال" : "Send"}</button>
        </form>
      )}
      {status && <small>{status}</small>}
    </div>
  );
}
