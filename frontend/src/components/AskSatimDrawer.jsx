import { useEffect, useRef, useState } from "react";
import { Info, Loader2, Send, ShieldAlert, X } from "lucide-react";
import { askSatim } from "../api/client";
import { checkGuardrail } from "../lib/guardrail";

const SAMPLE_PROMPTS = [
  "What should I handle first today?",
  "Which merchants have the lowest health score?",
  "Quels commerçants ont une activité inhabituelle cette semaine ?",
  "What is expected for the network next week?",
];

export default function AskSatimDrawer({ open, onClose, health }) {
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Ask about payment volumes, decline rates, anomalies or merchant health. Individual cardholder questions are blocked by policy.",
    },
  ]);
  const [input, setInput] = useState("");
  const endRef = useRef(null);

  const llmStatus = health?.llm ?? "disabled";
  const isAvailable = llmStatus === "up";

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && open && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const [busy, setBusy] = useState(false);

  async function handleSubmit(text) {
    const question = text.trim();
    if (!question || busy) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: question }]);

    // instant feedback for obvious cases; the backend applies the same rules and more
    const refusal = checkGuardrail(question);
    if (refusal) {
      setMessages((m) => [...m, { role: "assistant", text: refusal, refused: true }]);
      return;
    }

    setBusy(true);
    try {
      const res = await askSatim(question);
      setMessages((m) => [
        ...m,
        { role: "assistant", text: res.answer, refused: res.refused, evidence: res.evidence ?? [] },
      ]);
    } catch (err) {
      const text =
        err?.status === 503
          ? "The assistant's local model is not running right now. Start Ollama, then ask again."
          : err?.message || "The assistant could not answer. Please try again.";
      setMessages((m) => [...m, { role: "assistant", text, refused: true }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {open && <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={onClose} aria-hidden />}
      <aside
        role="dialog"
        aria-label="Ask SATIM"
        aria-hidden={!open}
        inert={!open}
        className={`fixed right-0 top-0 z-50 flex h-full w-full max-w-md flex-col border-l border-line bg-ink-900 shadow-2xl transition-transform duration-200 ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <header className="flex items-center justify-between border-b border-line px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold">Ask SATIM</h2>
            <p className="text-xs text-mist">Merchant-level operational assistant</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-mist hover:bg-ink-800">
            <X className="h-5 w-5" />
          </button>
        </header>

        {!isAvailable && (
          <div className="flex items-start gap-2 border-b border-line bg-amber-400/10 px-4 py-2.5 text-xs text-amber-100">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" aria-hidden />
            <span>
              Assistant status is <strong>{llmStatus}</strong> (reported by <code>/api/v1/health</code>). Client-side policy checks remain active.
            </span>
          </div>
        )}

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {messages.map((m, i) => (
            <div key={i} className={m.role === "user" ? "flex justify-end" : "flex"}>
              <div
                className={`max-w-[88%] rounded-xl px-3 py-2 text-sm leading-relaxed ${
                  m.role === "user"
                    ? "bg-brass text-ink-950"
                    : m.refused
                      ? "bg-amber-400/10 text-amber-100 ring-1 ring-amber-300/30"
                      : "bg-ink-800 text-slate-100"
                }`}
              >
                {m.refused && <ShieldAlert className="mb-1 h-4 w-4" aria-hidden />}
                <p className="whitespace-pre-line">{m.text}</p>
                {m.evidence?.length > 0 && (
                  <ul className="mt-2 space-y-1 border-t border-line/60 pt-2 text-xs text-mist">
                    {m.evidence.slice(0, 6).map((e) => (
                      <li key={`${e.label}-${e.value}`}>
                        <span className="text-slate-300">{e.label}:</span> {e.value}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          ))}
          {busy && (
            <div className="flex items-center gap-2 text-xs text-mist">
              <Loader2 className="h-4 w-4 animate-spin text-brass" aria-hidden /> Looking at the data…
            </div>
          )}
          <div ref={endRef} />
        </div>

        <div className="space-y-2 border-t border-line p-3">
          <div className="flex flex-wrap gap-1.5">
            {SAMPLE_PROMPTS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => handleSubmit(s)}
                disabled={busy}
                className="rounded-full border border-line px-2.5 py-1 text-xs text-mist hover:bg-ink-800"
              >
                {s}
              </button>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSubmit(input);
            }}
            className="flex gap-2"
          >
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={isAvailable ? "Ask in English, French or Darija" : "Assistant model is not running"}
              aria-label="Your question"
              className="flex-1 rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm placeholder:text-slate-500"
            />
            <button
              type="submit"
              disabled={!input.trim() || busy}
              aria-label="Send"
              className="rounded-lg bg-brass px-3 text-ink-950 disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      </aside>
    </>
  );
}
