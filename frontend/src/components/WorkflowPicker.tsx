import { useEffect, useState } from "react";
import { api } from "../api";
import type { Catalog } from "../types";

const GENERAL_EXAMPLES = [
  "I have a claim from BCBS TX PPO which was denied for CO 197. How can I fix this?",
  "UHC denied a claim with CO-16 and N290. What should I check?",
];

/** Start page: choose a billing workflow and an example claim line, or pick a suggested question.
 * Everything listed comes from the loaded knowledge base (GET /api/knowledge/catalog). */
export default function WorkflowPicker({ onSend }: { onSend: (q: string) => void }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<number[]>([0, 0]);

  useEffect(() => { api.get<Catalog>("/knowledge/catalog").then(setCatalog).catch((e) => setError(e.message)); }, []);

  if (error) return <p className="muted small">Billing workflows could not be loaded ({error}). You can still type a question.</p>;
  if (!catalog) return <p className="muted small">Loading billing workflows…</p>;
  if (catalog.workflows.length === 0) {
    return (
      <div className="examples">
        {GENERAL_EXAMPLES.map((ex) => <button key={ex} onClick={() => onSend(ex)}>{ex}</button>)}
      </div>
    );
  }

  return (
    <>
      <div className="pickers">
        {catalog.workflows.map((wf, n) => {
          const idx = Math.min(chosen[n] ?? 0, wf.scenarios.length - 1);
          const choice = wf.scenarios[idx];
          const setIdx = (v: number) => setChosen((prev) => { const out = [...prev]; out[n] = v; return out; });
          const lab = wf.key === "Laboratory";
          const settings = Object.entries(wf.settings).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(" · ");
          return (
            <section className={`pick ${lab ? "pick-lab" : "pick-pcp"}`} key={wf.key} aria-labelledby={`wf-${n}`}>
              <div className="pick-top">{lab ? "TESTS AND COLLECTIONS" : "PROFESSIONAL BILLING"}</div>
              <h3 id={`wf-${n}`}>{lab ? "Laboratory" : "Family medicine"}</h3>
              <div className="pick-sub">{wf.cases} synthetic cases · {settings}</div>
              <div className="pick-grid" role="group" aria-label={`${wf.title} procedure codes`}>
                {wf.codes.map((c) => (
                  <button type="button" key={c.code} title={c.service ?? undefined} aria-pressed={c.code === choice.code}
                    onClick={() => setIdx(wf.scenarios.findIndex((s) => s.code === c.code))}>{c.code}</button>
                ))}
              </div>
              <label>{choice.code} · {choice.service ?? "service label not loaded"}
                <select aria-label={`${wf.title} example claim lines`} value={idx} onChange={(e) => setIdx(Number(e.target.value))}>
                  {wf.scenarios.map((s, j) => (
                    <option key={j} value={j}>{s.code} · {s.payer} · {s.denial} · DX {s.dx}{s.setting && s.setting !== "Independent lab" && s.setting !== "PCP office" ? ` · ${s.setting}` : ""}</option>
                  ))}
                </select>
              </label>
              <p>{choice.question}</p>
              <p className="pick-cases">Matching previous fixes: {choice.cases.map((c) => c.fix_ref).join(", ")}</p>
              <button className="pick-go" onClick={() => onSend(choice.question)}>{lab ? "Review lab denial" : "Review PCP denial"} →</button>
            </section>
          );
        })}
      </div>

      {catalog.suggested.length > 0 && (
        <section className="suggested" aria-label="Suggested demonstration questions">
          <h3>Suggested questions</h3>
          <div className="examples">
            {catalog.suggested.map((s) => (
              <button key={s.label} onClick={() => onSend(s.question)} title={s.question}>
                <strong>{s.label}</strong><span>{s.question}</span>
                {s.follow_up && <span className="muted small">Then ask: “{s.follow_up}”</span>}
              </button>
            ))}
          </div>
        </section>
      )}

      {catalog.diagnoses.length > 0 && (
        <details className="dx-ref">
          <summary>Diagnosis reference · {catalog.diagnoses.length} ICD-10-CM codes · {catalog.diagnoses[0].version}</summary>
          <p className="muted small">Valid for dates of service {catalog.diagnoses[0].valid_from} to {catalog.diagnoses[0].valid_to}. A code description does not establish that a patient has the condition or that a service is covered.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Code</th><th>Description</th><th>Review tip</th></tr></thead>
            <tbody>{catalog.diagnoses.map((d) => (
              <tr key={d.code}><td><button className="link" onClick={() => onSend(`What does DX ${d.code} mean?`)}>{d.code}</button></td>
                <td>{d.description}</td><td className="small">{(d.note ?? "").replace(/^Review tip \([^)]*\): /, "")}</td></tr>))}
            </tbody>
          </table></div>
          <h4>Modifier review prompts</h4>
          <div className="table-wrap"><table>
            <thead><tr><th>Modifier</th><th>Question to answer from the record</th></tr></thead>
            <tbody>{catalog.modifiers.map((m) => <tr key={m.code}><td>{m.code}</td><td>{m.description.replace(/^Review question: /, "")}</td></tr>)}</tbody>
          </table></div>
          <p className="muted small">Never change a diagnosis or add a modifier only to obtain payment.</p>
        </details>
      )}
    </>
  );
}
