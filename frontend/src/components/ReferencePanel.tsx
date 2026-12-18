import { useEffect, useRef } from "react";
import { fmtDate, label } from "../api";
import type { CodeInfo, Fix, Source } from "../types";

export type Reference = { kind: "source"; item: Source } | { kind: "fix"; item: Fix } | { kind: "code"; item: CodeInfo };

export default function ReferencePanel({ reference, onClose }: { reference: Reference; onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  let body;
  if (reference.kind === "source") {
    const s = reference.item;
    body = (
      <>
        <h2>{s.ref} · {s.title}</h2>
        <dl className="kv">
          {s.policy_number && <><dt>Document no.</dt><dd>{s.policy_number}</dd></>}
          <dt>Type</dt><dd>{s.doc_role === "internal_sop" ? "Internal SOP" : label(s.doc_role)}</dd>
          <dt>Payer</dt><dd>{s.payer === "ANY" ? "Any payer (general)" : s.payer}</dd>
          <dt>Section</dt><dd>{s.page_or_section}</dd>
          <dt>Effective</dt><dd>{fmtDate(s.effective_from)} to {s.effective_to ? fmtDate(s.effective_to) : "open"}</dd>
          <dt>Applies to</dt><dd>{s.scope}</dd>
          {s.url && <><dt>Official link</dt><dd><a href={s.url} target="_blank" rel="noreferrer noopener">{s.url}</a></dd></>}
        </dl>
        <h3>Passage</h3>
        <div className="excerpt">{s.excerpt}</div>
      </>
    );
  } else if (reference.kind === "fix") {
    const f = reference.item;
    body = (
      <>
        <h2>{f.ref ? `${f.ref} · ` : ""}Past fix {f.fix_ref}</h2>
        {f.data_origin === "synthetic" && <p className="notice">Synthetic example for development, not a real case.</p>}
        <dl className="kv">
          <dt>Payer / plan</dt><dd>{f.payer}{f.plan_type ? ` · ${f.plan_type}` : ""}{f.state ? ` · ${f.state}` : ""}</dd>
          <dt>Denial</dt><dd>{[f.group_code && f.carc ? `${f.group_code}-${f.carc}` : f.carc, ...f.rarcs].filter(Boolean).join(" ")}</dd>
          <dt>Outcome</dt><dd><span className={`badge ${f.outcome === "paid" ? "b-ok" : f.outcome === "upheld" ? "b-bad" : "b-warn"}`}>{f.outcome_label}</span></dd>
          {f.resolved_on && <><dt>Resolved</dt><dd>{fmtDate(f.resolved_on)}</dd></>}
          {f.match_reasons && f.match_reasons.length > 0 && <><dt>Why shown</dt><dd>{f.match_reasons.join(", ")}</dd></>}
        </dl>
        <h3>Root cause</h3><p>{f.root_cause}</p>
        <h3>What was done</h3><p>{f.fix_applied}</p>
        {f.documents_used && <><h3>Documents used</h3><p>{f.documents_used}</p></>}
        <p className="muted small">A past fix shows what worked for this team before. It is not payer policy.</p>
      </>
    );
  } else {
    const c = reference.item;
    body = (
      <>
        <h2>{c.ref} · {c.code_type} {c.code}</h2>
        <p>{c.found ? c.description : "Not in the loaded code tables."}</p>
        {c.note && <p className="notice">{c.note}</p>}
      </>
    );
  }

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Reference">
        <div className="row"><span className="spacer" /><button ref={closeRef} onClick={onClose}>Close</button></div>
        {body}
      </aside>
    </>
  );
}
