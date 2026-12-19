import type { Reference } from "./ReferencePanel";
import type { CodeInfo, Details, Fix } from "../types";

export const OUTCOME_BADGE: Record<string, [string, string]> = {
  paid: ["b-ok", "Paid"],
  partially_paid: ["b-warn", "Partially paid"],
  upheld: ["b-bad", "Denial upheld"],
  pending: ["b-muted", "Pending"],
};

export function OutcomeBadge({ outcome }: { outcome: string }) {
  const [cls, text] = OUTCOME_BADGE[outcome] ?? ["b-muted", outcome];
  return <span className={`badge ${cls}`}>{text}</span>;
}

const LINE_TYPES = new Set(["CPT", "HCPCS", "ICD-10-CM", "MODIFIER"]);

/** Procedure, diagnosis and modifier information for the claim line, from the exact code tables. */
export function ClaimLineCard({ d, onOpen }: { d: Details; onOpen: (r: Reference) => void }) {
  const codes = d.codes.filter((c) => LINE_TYPES.has(c.code_type));
  const cl = d.claim_line;
  if (!codes.length && !cl?.workflow && !cl?.setting) return null;
  const row = (c: CodeInfo) => (
    <li key={c.ref}>
      <button type="button" className="link" onClick={() => onOpen({ kind: "code", item: c })}>{c.code_type} {c.code}</button>{" "}
      {c.found ? <span>{c.code_type === "MODIFIER" ? c.description?.replace(/^Review question: /, "") : c.description}</span>
        : <span className="bad-text">not verified for this date or not in the loaded tables</span>}
      {c.found && c.code_type === "ICD-10-CM" && c.version_label && <span className="muted small"> · {c.version_label}</span>}
    </li>
  );
  return (
    <section className="claim-line" aria-label="Claim line">
      <div className="cl-head">
        <strong>Claim line</strong>
        {cl?.workflow && <span className={`badge ${cl.workflow === "Laboratory" ? "b-lab" : "b-pcp"}`}>{cl.workflow}</span>}
        {cl?.setting && <span className="badge b-muted">{cl.setting}</span>}
      </div>
      {codes.length > 0 && <ul>{codes.map(row)}</ul>}
    </section>
  );
}

/** Previous fixes as cards: case ID, root cause, corrective action, evidence reviewed, outcome and why it matched. */
export function PreviousFixes({ fixes, onOpen }: { fixes: Fix[]; onOpen: (r: Reference) => void }) {
  if (!fixes.length) return null;
  const synthetic = fixes.every((f) => f.data_origin === "synthetic");
  return (
    <section className="fm-history" aria-label="Previous fixes">
      <div className="fm-hdr"><strong>Previous fixes</strong><span>{synthetic ? "Synthetic examples, not payer policy" : "Examples, not payer policy"}</span></div>
      <div className="fm-grid">
        {fixes.map((f) => (
          <button key={f.fix_ref} type="button" className="fm-case" onClick={() => onOpen({ kind: "fix", item: f })}>
            <div className="fm-hdr"><strong>{f.ref ? `${f.ref} · ` : ""}{f.fix_ref}</strong><OutcomeBadge outcome={f.outcome} /></div>
            {f.procedure && <div className="small muted">{[f.setting, `${f.procedure}${f.service ? ` ${f.service}` : ""}`, f.diagnosis && `DX ${f.diagnosis}`].filter(Boolean).join(" · ")}</div>}
            <div><span className="fm-label">Root cause</span>{f.root_cause.replace(/^Synthetic [^|]+\|[^|]+\|\s*DX [A-Z0-9.]+\.\s*/, "")}</div>
            <div><span className="fm-label">Corrective action</span>{f.fix_applied}</div>
            {f.documents_used && <div><span className="fm-label">Documents reviewed</span>{f.documents_used}</div>}
            {f.match_reasons && f.match_reasons.length > 0 && <div className="small muted"><span className="fm-label">Why it matched</span>{f.match_reasons.join(" · ")}</div>}
            <div className="fm-link">Open details →</div>
          </button>
        ))}
      </div>
    </section>
  );
}
