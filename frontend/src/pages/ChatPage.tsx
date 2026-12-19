import { useCallback, useEffect, useRef, useState } from "react";
import { api, chatStream } from "../api";
import { ClaimLineCard, PreviousFixes } from "../components/CaseCards";
import Markdown from "../components/Markdown";
import ReferencePanel, { type Reference } from "../components/ReferencePanel";
import WorkflowPicker from "../components/WorkflowPicker";
import type { ChatMessage, ConversationSummary, Details } from "../types";

const SOURCE_KIND: Record<string, string> = {
  official_summary: "Official (summary)", payer_document: "Payer", internal_guidance: "Internal", general_reference: "Reference",
};

function relTime(iso: string): string {
  const d = new Date(iso);
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days < 1) return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (days < 7) return d.toLocaleDateString([], { weekday: "short" });
  return d.toLocaleDateString();
}

function findRef(details: Details | null, ref: string): Reference | null {
  if (!details) return null;
  const s = details.sources.find((x) => x.ref === ref);
  if (s) return { kind: "source", item: s };
  const f = details.fixes.find((x) => x.ref === ref);
  if (f) return { kind: "fix", item: f };
  const c = details.codes.find((x) => x.ref === ref);
  if (c) return { kind: "code", item: c };
  return null;
}

function AssistantMessage({ m, onOpen, followUp, onSend }: { m: ChatMessage; onOpen: (r: Reference) => void; followUp?: string; onSend?: (q: string) => void }) {
  const d = m.details;
  const cite = (ref: string) => { const r = findRef(d, ref); if (r) onOpen(r); };
  return (
    <div className="msg msg-assistant">
      {d && d.notices.length > 0 && (
        <div className="notices">{d.notices.map((n, i) => <p key={i} className="notice">{n}</p>)}</div>
      )}
      {d && <ClaimLineCard d={d} onOpen={onOpen} />}
      {d && <PreviousFixes fixes={d.fixes} onOpen={onOpen} />}
      {m.content ? <Markdown text={m.content} onCite={cite} /> : m.pending && <p className="muted typing">{m.status || "Working…"}</p>}
      {m.error && <p className="error" role="alert">{m.error}</p>}
      {d && d.warnings.length > 0 && (
        <details className="warnings">
          <summary>{d.warnings.length} automatic check{d.warnings.length > 1 ? "s" : ""} flagged this answer</summary>
          <ul>{d.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </details>
      )}
      {d && !m.pending && (
        <div className="refs">
          {d.codes.filter((c) => c.code_type === "CARC" || c.code_type === "RARC").map((c) => (
            <button key={c.ref} className="chip chip-C" onClick={() => onOpen({ kind: "code", item: c })} title={c.description ?? "Not found"}>
              {c.ref} · {c.code_type} {c.code}
            </button>
          ))}
          {d.sources.map((s) => (
            <button key={s.ref} className="chip chip-P" onClick={() => onOpen({ kind: "source", item: s })} title={s.title}>
              {s.ref} · {s.evidence_type ? `${SOURCE_KIND[s.evidence_type]} · ` : ""}{s.policy_number || s.title}{s.source_id === "PCP-LAB-V4" ? ` (${s.title.slice(-4)})` : ""}
            </button>
          ))}
          {d.fixes.map((f) => (
            <button key={f.ref} className="chip chip-F" onClick={() => onOpen({ kind: "fix", item: f })} title={f.root_cause}>
              {f.ref} · {f.fix_ref} ({f.outcome_label.toLowerCase()}){f.data_origin === "synthetic" ? " · synthetic" : ""}
            </button>
          ))}
        </div>
      )}
      {d && !m.pending && (
        <p className="meta">
          {d.generation_mode === "fallback" ? "Reference view: the local model was unavailable, so only the matched records are listed" : m.model ? `Answered by ${m.model}` : ""}
          {m.latency_ms ? ` · ${(m.latency_ms / 1000).toFixed(1)} s` : ""}
          {" · Review before acting; nothing is sent to the payer."}
        </p>
      )}
      {followUp && onSend && !m.pending && (
        <div className="follow-up"><span className="muted small">Try a follow-up:</span>
          <button type="button" onClick={() => onSend(followUp)}>{followUp}</button></div>
      )}
    </div>
  );
}

// The demonstration follow-up for the Medicare HbA1c example (diagnosis change on the same claim line).
function followUpFor(question: string | undefined): string | undefined {
  if (question && /Original Medicare/i.test(question) && /\b83036\b/.test(question) && /CO-50/i.test(question) && /E11\.65/.test(question)) {
    return "What if the documented DX was E11.9 instead?";
  }
  return undefined;
}

export default function ChatPage() {
  const [convs, setConvs] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reference, setReference] = useState<Reference | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadConvs = useCallback(() => api.get<ConversationSummary[]>("/conversations").then(setConvs).catch((e) => setError(e.message)), []);
  useEffect(() => { loadConvs(); }, [loadConvs]);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [messages]);

  const open = async (id: number) => {
    abortRef.current?.abort();
    setError(null);
    setSidebarOpen(false);
    try {
      const c = await api.get<{ messages: ChatMessage[] }>(`/conversations/${id}`);
      setActiveId(id);
      setMessages(c.messages);
    } catch (e: any) { setError(e.message); }
  };

  const newChat = () => { abortRef.current?.abort(); setActiveId(null); setMessages([]); setError(null); setSidebarOpen(false); };

  const rename = async (c: ConversationSummary) => {
    const title = window.prompt("Rename chat", c.title)?.trim();
    if (!title || title === c.title) return;
    try { await api.patch(`/conversations/${c.id}`, { title }); loadConvs(); } catch (e: any) { setError(e.message); }
  };

  const remove = async (c: ConversationSummary) => {
    if (!window.confirm(`Delete "${c.title}"? This permanently removes the chat.`)) return;
    try {
      await api.del(`/conversations/${c.id}`);
      if (c.id === activeId) newChat();
      loadConvs();
    } catch (e: any) { setError(e.message); }
  };

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setError(null);
    setBusy(true);
    const pendingId = `pending-${Date.now()}`;
    setMessages((ms) => [...ms, { id: `u-${Date.now()}`, role: "user", content: message, details: null },
      { id: pendingId, role: "assistant", content: "", details: null, pending: true, status: "Reading the question…" }]);
    const patch = (fn: (m: ChatMessage) => ChatMessage) => setMessages((ms) => ms.map((m) => (m.id === pendingId ? fn(m) : m)));
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      await chatStream({ message, conversation_id: activeId }, (kind, p) => {
        if (kind === "conversation") setActiveId(p.conversation_id);
        else if (kind === "status") patch((m) => ({ ...m, status: `${p}…` }));
        else if (kind === "context") patch((m) => ({ ...m, details: p as Details }));
        else if (kind === "delta") patch((m) => ({ ...m, content: m.content + p }));
        else if (kind === "done") { setActiveId(p.conversation_id); patch(() => p.message as ChatMessage); loadConvs(); }
        else if (kind === "error") patch((m) => ({ ...m, pending: false, error: p.detail ?? "Something went wrong." }));
      }, ctrl.signal);
    } catch (e: any) {
      if (e.name !== "AbortError") patch((m) => ({ ...m, pending: false, error: e.message }));
    } finally {
      setBusy(false);
      setMessages((ms) => ms.map((m) => (m.id === pendingId ? { ...m, pending: false } : m)));
    }
  };

  return (
    <div className="chat-layout">
      <aside className={`history ${sidebarOpen ? "open" : ""}`} aria-label="Chat history">
        <button className="primary block" onClick={newChat}>+ New chat</button>
        {convs.length === 0 && <p className="muted small">No previous chats yet.</p>}
        <ul>
          {convs.map((c) => (
            <li key={c.id} className={c.id === activeId ? "active" : ""}>
              <button className="conv" onClick={() => open(c.id)} title={c.title}>
                <span className="conv-title">{c.title}</span>
                <span className="conv-time">{relTime(c.updated_at)}</span>
              </button>
              <span className="conv-actions">
                <button className="icon" onClick={() => rename(c)} aria-label={`Rename ${c.title}`} title="Rename">✎</button>
                <button className="icon" onClick={() => remove(c)} aria-label={`Delete ${c.title}`} title="Delete">✕</button>
              </span>
            </li>
          ))}
        </ul>
      </aside>

      <section className="thread">
        <div className="thread-bar">
          <button className="history-toggle" onClick={() => setSidebarOpen((v) => !v)} aria-expanded={sidebarOpen}>History</button>
          <span className="muted small">Synthetic or de-identified details only. No patient names, member IDs or dates of birth.</span>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="messages" aria-live="polite">
          {messages.length === 0 && (
            <div className="empty">
              <h2>Choose a billing workflow</h2>
              <p className="muted">Pick a code and an example claim line, or type your own question. Name the payer, plan, denial code, procedure and diagnosis
                for the disputed line. Answers combine the code tables, payer policy summaries, internal SOPs and previous fixes; every historical case shown here is fictional.</p>
              <WorkflowPicker onSend={send} />
            </div>
          )}
          {messages.map((m, i) => m.role === "user"
            ? <div key={m.id} className="msg msg-user">{m.content}</div>
            : <AssistantMessage key={m.id} m={m} onOpen={setReference} onSend={send}
                followUp={i === messages.length - 1 ? followUpFor(messages[i - 1]?.content) : undefined} />)}
          <div ref={endRef} />
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <label htmlFor="q" className="sr-only">Your question</label>
          <textarea id="q" value={input} onChange={(e) => setInput(e.target.value)} maxLength={4000} rows={2}
            placeholder="e.g. Original Medicare. Independent lab. CO-50 on 83036, DX E11.65"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} />
          <button className="primary" type="submit" disabled={busy || !input.trim()}>{busy ? "Answering…" : "Send"}</button>
        </form>
      </section>

      {reference && <ReferencePanel reference={reference} onClose={() => setReference(null)} />}
    </div>
  );
}
