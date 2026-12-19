import { useEffect, useRef } from "react";
import { fmtDate, label } from "../api";
import { OutcomeBadge } from "./CaseCards";
import type { CodeInfo, Fix, Source } from "../types";

const EVIDENCE: Record<string, string> = {
  official_summary: "Independent summary of official payer guidance",
  payer_document: "Payer document",
  internal_guidance: "Internal guidance (SOP)",
  general_reference: "General reference",
};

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
          <dt>Type</dt><dd>{s.evidence_type ? EVIDENCE[s.evidence_type] : s.doc_role === "internal_sop" ? "Internal SOP" : label(s.doc_role)}</dd>
          <dt>Payer</dt><dd>{s.payer === "ANY" ? "Any payer (general)" : s.payer}</dd>
          <dt>Section</dt><dd>{s.page_or_section}</dd>
          <dt>Effective</dt><dd>{fmtDate(s.effective_from)} to {s.effective_to ? fmtDate(s.effective_to) : "open"}</dd>
          <dt>Applies to</dt><dd>{s.scope}</dd>
          {s.url && <><dt>{s.evidence_type === "official_summary" ? "Original document" : "Official link"}</dt><dd><a href={s.url} target="_blank" rel="noreferrer noopener">{s.url}</a></dd></>}
        </dl>
        {s.evidence_type === "official_summary" && (
          <p className="notice">This passage is an independent summary written for this knowledge base, not the payer's own wording.
            Check the original document (linked above) and the applicable plan and contract before acting.</p>
        )}
        <h3>Passage</h3>
        <div className="excerpt">{s.excerpt}</div>
      </>
    );
  } else if (reference.kind === "fix") {
    const f = reference.item;
    body = (
      <>
        <h2>{f.ref ? `${f.ref} · ` : ""}Previous fix {f.fix_ref}</h2>
        {f.data_origin === "synthetic" && <p className="notice">Synthetic historical example: fictional, not a real claim and not payer policy. Its outcome does not predict this claim.</p>}
        <dl className="kv">
          <dt>Payer / plan</dt><dd>{f.payer}{f.plan_type ? ` · ${f.plan_type}` : ""}{f.state ? ` · ${f.state}` : ""}</dd>
          {f.workflow && <><dt>Workflow</dt><dd>{f.workflow}{f.setting ? ` · ${f.setting}` : ""}</dd></>}
          {f.procedure && <><dt>Procedure</dt><dd>{f.procedure}{f.service ? ` · ${f.service}` : ""}</dd></>}
          {f.diagnosis && <><dt>Diagnosis</dt><dd>{f.diagnosis}</dd></>}
          {f.modifiers && f.modifiers.length > 0 && <><dt>Modifiers</dt><dd>{f.modifiers.join(", ")}</dd></>}
          <dt>Denial</dt><dd>{[f.group_code && f.carc ? `${f.group_code}-${f.carc}` : f.carc, ...f.rarcs].filter(Boolean).join(" ")}</dd>
          <dt>Payment outcome</dt><dd><OutcomeBadge outcome={f.outcome} /></dd>
          {f.linked_note && <><dt>Related policy note</dt><dd>{f.linked_note}</dd></>}
          {f.resolved_on && <><dt>Resolved</dt><dd>{fmtDate(f.resolved_on)}</dd></>}
          {f.match_reasons && f.match_reasons.length > 0 && <><dt>Why shown</dt><dd>{f.match_reasons.join(", ")}</dd></>}
        </dl>
        <h3>Root cause</h3><p>{f.root_cause}</p>
        <h3>Previous corrective action</h3><p>{f.fix_applied}</p>
        {f.documents_used && <><h3>Documents reviewed</h3><p>{f.documents_used}</p></>}
        <p className="muted small">A previous fix shows what was done on an earlier claim. It is not payer policy and does not establish coverage.</p>
      </>
    );
  } else {
    const c = reference.item;
    body = (
      <>
        <h2>{c.ref} · {c.code_type} {c.code}</h2>
        <p>{c.found ? c.description : "Not verified for this date or not in the loaded code tables."}</p>
        {c.found && c.notes && <p>{c.notes}</p>}
        <dl className="kv">
          {c.version_label && <><dt>Code set</dt><dd>{c.version_label}</dd></>}
          {c.valid_to && <><dt>Valid through</dt><dd>{fmtDate(c.valid_to)}</dd></>}
          {c.source_url && <><dt>Source</dt><dd><a href={c.source_url} target="_blank" rel="noreferrer noopener">{c.source_url}</a></dd></>}
        </dl>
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
