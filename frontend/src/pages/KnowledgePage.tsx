import { Fragment, useCallback, useEffect, useState } from "react";
import { api, fmtDate, label } from "../api";
import ReferencePanel, { type Reference } from "../components/ReferencePanel";
import type { Fix, HealthComponent } from "../types";

interface SourceRow {
  source_id: string; title: string; publisher: string; url: string; doc_role: string; license_status: string;
  ingestion_method: string; payer: string | null; state: string; documents: number; chunks: number;
  effective_range: [string, string] | null; latest_refresh: string | null; last_error: string | null; notes: string | null;
}

const OUTCOMES = [["paid", "Paid"], ["partially_paid", "Partially paid"], ["upheld", "Denial upheld"], ["pending", "Pending"]];
const STATE_BADGE: Record<string, string> = { READY: "b-ok", MANUAL_REQUIRED: "b-warn", EMPTY: "b-warn", STALE: "b-warn", BLOCKED: "b-bad", FAILED: "b-bad" };

function FixesTab() {
  const [fixes, setFixes] = useState<Fix[]>([]);
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [adding, setAdding] = useState(false);
  const [reference, setReference] = useState<Reference | null>(null);

  const load = useCallback(() => {
    const p = new URLSearchParams();
    if (q.trim()) p.set("q", q.trim());
    api.get<Fix[]>(`/fixes?${p}`).then(setFixes).catch((e) => setMsg({ ok: false, text: e.message }));
  }, [q]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);

  const add = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const s = (k: string) => (String(f.get(k) ?? "").trim() || null);
    try {
      const created = await api.post<Fix>("/fixes", {
        payer: s("payer"), plan_type: s("plan_type"), state: s("state"), group_code: s("group_code"), carc: s("carc"),
        rarcs: (s("rarcs") ?? "").split(/[\s,]+/).filter(Boolean), root_cause: s("root_cause"), fix_applied: s("fix_applied"),
        documents_used: s("documents_used"), outcome: s("outcome"), resolved_on: s("resolved_on"),
      });
      setMsg({ ok: true, text: `Saved ${created.fix_ref}.` });
      setAdding(false);
      load();
    } catch (err: any) { setMsg({ ok: false, text: err.message }); }
  };

  const importFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api.form<{ imported: number }>("/fixes/import", fd);
      setMsg({ ok: true, text: `Imported ${r.imported} fix(es) from ${file.name}. Rows whose reference already exists were skipped.` });
      load();
    } catch (err: any) { setMsg({ ok: false, text: err.message }); }
  };

  const remove = async (fx: Fix) => {
    if (!window.confirm(`Delete past fix ${fx.fix_ref}?`)) return;
    try { await api.del(`/fixes/${fx.id}`); load(); } catch (err: any) { setMsg({ ok: false, text: err.message }); }
  };

  const synthetic = fixes.filter((f) => f.data_origin === "synthetic").length;

  return (
    <>
      <p className="muted">How your team resolved earlier denials. The chatbot shows the closest matches (same denial code first, then same payer) alongside policy sources. Past fixes are examples, not payer policy.</p>
      {synthetic > 0 && <p className="notice">{synthetic} of the {fixes.length} fixes shown are synthetic development examples. Replace them with your team's de-identified history.</p>}
      <div className="row wrap">
        <input type="search" placeholder="Search root cause, fix or payer" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search past fixes" />
        <span className="spacer" />
        <button onClick={() => setAdding((v) => !v)}>{adding ? "Cancel" : "Add a fix"}</button>
        <label className="button">Import CSV/XLSX<input type="file" accept=".csv,.xlsx" onChange={importFile} hidden /></label>
      </div>
      <p className="muted small">Import columns: <code>payer, carc, root_cause, fix_applied, outcome</code> (required) plus optional <code>fix_ref, plan_type, state, group_code, rarcs, category, documents_used, resolved_on, notes</code>. Outcome is one of paid, partially_paid, upheld, pending. Files with patient identifiers are rejected.</p>
      {msg && <p className={msg.ok ? "success" : "error"} role="status">{msg.text}</p>}

      {adding && (
        <form className="card form-grid" onSubmit={add}>
          <label>Payer*<input name="payer" required placeholder="BCBS TX" /></label>
          <label>Plan type<input name="plan_type" placeholder="PPO" /></label>
          <label>State<input name="state" maxLength={2} placeholder="TX" /></label>
          <label>Group code<input name="group_code" maxLength={2} placeholder="CO" /></label>
          <label>CARC*<input name="carc" required maxLength={4} placeholder="197" /></label>
          <label>RARCs<input name="rarcs" placeholder="N54, M62" /></label>
          <label className="span2">Root cause*<textarea name="root_cause" required rows={2} /></label>
          <label className="span2">What fixed it*<textarea name="fix_applied" required rows={3} /></label>
          <label className="span2">Documents used<input name="documents_used" /></label>
          <label>Outcome*<select name="outcome" required defaultValue="paid">{OUTCOMES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
          <label>Resolved on<input name="resolved_on" type="date" /></label>
          <div className="span2 row"><span className="muted small">No patient names, member IDs, claim numbers or dates of birth.</span><span className="spacer" /><button className="primary" type="submit">Save fix</button></div>
        </form>
      )}

      <div className="table-wrap">
        <table>
          <thead><tr><th>Ref</th><th>Payer / plan</th><th>Denial</th><th>Root cause</th><th>Outcome</th><th /></tr></thead>
          <tbody>
            {fixes.length === 0 && <tr><td colSpan={6} className="muted">No past fixes{q ? " match this search" : " loaded yet"}.</td></tr>}
            {fixes.map((f) => (
              <tr key={f.id}>
                <td><button className="link" onClick={() => setReference({ kind: "fix", item: f })}>{f.fix_ref}</button>{f.data_origin === "synthetic" && <span className="badge b-muted">synthetic</span>}</td>
                <td>{f.payer}{f.plan_type ? ` · ${f.plan_type}` : ""}</td>
                <td className="nowrap">{f.group_code ? `${f.group_code}-` : ""}{f.carc}{f.rarcs.length ? ` ${f.rarcs.join(" ")}` : ""}</td>
                <td className="clip">{f.root_cause}</td>
                <td><span className={`badge ${f.outcome === "paid" ? "b-ok" : f.outcome === "upheld" ? "b-bad" : "b-warn"}`}>{f.outcome_label}</span></td>
                <td><button className="icon" onClick={() => remove(f)} aria-label={`Delete ${f.fix_ref}`} title="Delete">✕</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {reference && <ReferencePanel reference={reference} onClose={() => setReference(null)} />}
    </>
  );
}

function SourcesTab() {
  const [rows, setRows] = useState<SourceRow[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => api.get<SourceRow[]>("/sources").then(setRows).catch((e) => setMsg({ ok: false, text: e.message })), []);
  useEffect(() => { load(); }, [load]);

  const upload = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const file = f.get("file") as File | null;
    if (!file || !file.name) { setMsg({ ok: false, text: "Choose a file." }); return; }
    const s = (k: string) => (String(f.get(k) ?? "").trim() || undefined);
    const meta = {
      source_id: s("source_id"), title: s("title"), policy_number: s("policy_number"), payer: s("payer"),
      products: s("products"), jurisdictions: s("jurisdictions"), effective_from: s("effective_from"), effective_to: s("effective_to"),
      source_url: s("source_url"), license_status: s("license_status"), topic: s("topic"),
    };
    const fd = new FormData();
    fd.append("file", file);
    fd.append("metadata", JSON.stringify(meta));
    setBusy(true);
    try {
      const r = await api.form<{ import_status: string; chunks?: number; version_id?: string }>("/ingestion/import", fd);
      setMsg({ ok: true, text: r.import_status === "duplicate" ? "This exact file is already indexed; nothing changed." : `Imported ${file.name}${r.chunks ? ` (${r.chunks} passages)` : ""}.` });
      form.reset();
      load();
    } catch (err: any) { setMsg({ ok: false, text: err.message }); }
    finally { setBusy(false); }
  };

  const visible = showAll ? rows : rows.filter((r) => r.documents > 0);

  return (
    <>
      <p className="muted">Policies and SOPs the chatbot can quote. Only documents indexed here are used; public payer and CMS sources stay blocked until their licence or access terms are reviewed.</p>
      <details className="card">
        <summary><strong>Add a policy or SOP document</strong></summary>
        <form className="form-grid" onSubmit={upload}>
          <label className="span2">File* (PDF, DOCX, TXT, MD, CSV, XLSX)<input name="file" type="file" required accept=".pdf,.docx,.txt,.md,.csv,.xlsx,.html" /></label>
          <label>Source*<select name="source_id" required defaultValue="INTERNAL-SOP">
            {rows.map((r) => <option key={r.source_id} value={r.source_id}>{r.source_id}: {r.title}</option>)}
          </select></label>
          <label>Your attestation*<select name="license_status" required defaultValue="manual">
            <option value="manual">Approved internal / manual copy</option>
            <option value="permitted">Public, use permitted</option>
            <option value="licensed">Licensed</option>
          </select></label>
          <label>Title<input name="title" /></label>
          <label>Policy / document number<input name="policy_number" /></label>
          <label>Payer<input name="payer" placeholder="Blue Cross Blue Shield of Texas, or ANY" /></label>
          <label>Plan types<input name="products" placeholder="PPO, HMO" /></label>
          <label>States / jurisdictions<input name="jurisdictions" placeholder="TX" /></label>
          <label>Topic<input name="topic" placeholder="timely_filing" /></label>
          <label>Effective from<input name="effective_from" type="date" /></label>
          <label>Effective to<input name="effective_to" type="date" /></label>
          <label className="span2">Official URL<input name="source_url" type="url" /></label>
          <div className="span2 row"><span className="muted small">Policy documents only. Never upload claim or patient files here.</span><span className="spacer" /><button className="primary" type="submit" disabled={busy}>{busy ? "Importing…" : "Import"}</button></div>
        </form>
      </details>
      {msg && <p className={msg.ok ? "success" : "error"} role="status">{msg.text}</p>}
      <div className="row"><label className="inline"><input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Show sources with no documents ({rows.length - rows.filter((r) => r.documents > 0).length})</label></div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Source</th><th>Payer</th><th>Status</th><th>Docs</th><th>Effective range</th><th>Access</th></tr></thead>
          <tbody>
            {visible.length === 0 && <tr><td colSpan={6} className="muted">No documents indexed yet. Run <code>python scripts/seed_demo.py</code> or import a file above.</td></tr>}
            {visible.map((r) => (
              <tr key={r.source_id}>
                <td><strong>{r.source_id}</strong><div className="muted small">{r.title}</div>{r.last_error && <div className="error small">{r.last_error}</div>}</td>
                <td>{r.payer ?? "—"}</td>
                <td><span className={`badge ${STATE_BADGE[r.state] ?? "b-muted"}`}>{label(r.state)}</span></td>
                <td>{r.documents}</td>
                <td className="nowrap">{r.effective_range ? `${fmtDate(r.effective_range[0])} – ${fmtDate(r.effective_range[1])}` : "—"}</td>
                <td>{label(r.license_status)}{r.url && <> · <a href={r.url} target="_blank" rel="noreferrer noopener">site</a></>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function StatusTab() {
  const [health, setHealth] = useState<{ status: string; components: HealthComponent[]; config: Record<string, unknown> } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { setErr(null); api.get<typeof health>("/health").then(setHealth).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      <div className="row"><p className="muted">Local services this chatbot depends on. Nothing here calls the internet.</p><span className="spacer" /><button onClick={load}>Refresh</button></div>
      {err && <p className="error">{err}</p>}
      {health && (
        <>
          <div className="table-wrap"><table>
            <tbody>{health.components.map((c) => (
              <tr key={c.name}><td><strong>{label(c.name)}</strong></td><td><span className={`badge ${c.status === "ok" ? "b-ok" : c.status === "degraded" ? "b-warn" : "b-bad"}`}>{c.status}</span></td><td>{c.detail}</td></tr>
            ))}</tbody>
          </table></div>
          <dl className="kv card">{Object.entries(health.config).map(([k, v]) => <Fragment key={k}><dt>{label(k)}</dt><dd>{String(v)}</dd></Fragment>)}</dl>
        </>
      )}
    </>
  );
}

interface OriginalDoc {
  ref_id: string; publisher: string; reference: string; topic: string; version: string; source_pages: string | null;
  file: string | null; pdf_pages: number | null; url: string; companion_url: string | null; file_status: string; summaries: string[];
}

function OriginalsTab() {
  const [docs, setDocs] = useState<OriginalDoc[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => { api.get<OriginalDoc[]>("/knowledge/references").then(setDocs).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { load(); }, [load]);
  const reload = async () => {
    setMsg("Reloading…");
    try {
      const r = await api.post<{ status: string; path: string }[]>("/knowledge/reload");
      setMsg(r.map((x) => `${x.path}: ${x.status}`).join("; ") || "No knowledge packages are configured.");
      load();
    } catch (e: any) { setMsg(e.message); }
  };
  const badge = { verified: "b-ok", checksum_mismatch: "b-bad", missing: "b-warn" } as Record<string, string>;
  return (
    <>
      <div className="row">
        <p className="muted">Original publisher documents behind the policy summaries. They are supporting references kept outside the search index;
          the checksum of each local copy is verified when the knowledge package loads.</p>
        <span className="spacer" /><button onClick={reload}>Reload packages</button>
      </div>
      {msg && <p className="muted small">{msg}</p>}
      {err && <p className="error">{err}</p>}
      {docs && docs.length === 0 && <p className="muted">No knowledge package with original documents is loaded.</p>}
      {docs && docs.length > 0 && (
        <div className="table-wrap"><table>
          <thead><tr><th>ID</th><th>Document</th><th>Version</th><th>Pages used</th><th>Summaries</th><th>Local copy</th></tr></thead>
          <tbody>{docs.map((d) => (
            <tr key={d.ref_id}>
              <td>{d.ref_id}</td>
              <td><a href={d.url} target="_blank" rel="noreferrer noopener">{d.publisher} · {d.reference}</a><div className="small muted">{d.topic}</div></td>
              <td className="small">{d.version}</td>
              <td className="small">{d.source_pages ?? "—"}</td>
              <td className="small">{d.summaries.join(", ") || "—"}</td>
              <td><span className={`badge ${badge[d.file_status] ?? "b-muted"}`}>{label(d.file_status)}</span>
                {d.file && <div className="small muted">{d.file}{d.pdf_pages ? ` · ${d.pdf_pages} pp.` : ""}</div>}</td>
            </tr>))}
          </tbody>
        </table></div>
      )}
    </>
  );
}

export default function KnowledgePage() {
  const [tab, setTab] = useState<"fixes" | "sources" | "originals" | "status">("fixes");
  return (
    <div className="page">
      <div className="tabs" role="tablist">
        {([["fixes", "Past fixes"], ["sources", "Policies & SOPs"], ["originals", "Original documents"], ["status", "System status"]] as const).map(([k, t]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{t}</button>
        ))}
      </div>
      {tab === "fixes" ? <FixesTab /> : tab === "sources" ? <SourcesTab /> : tab === "originals" ? <OriginalsTab /> : <StatusTab />}
    </div>
  );
}
