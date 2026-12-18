"""Evaluate the chatbot against labelled synthetic questions (data/sample/eval/questions.yaml).

  python scripts/evaluate.py              # deterministic: parsing, past-fix ranking, retrieval, notices (seconds)
  python scripts/evaluate.py --llm        # also writes every answer with the local model (slow on CPU)
  python scripts/evaluate.py --llm --write --only Q01,Q07

Runs in an in-memory database seeded from data/sample; never touches data/local.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["QDRANT_MODE"] = "memory"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llm", action="store_true", help="generate answers with the configured local model")
    ap.add_argument("--only", help="comma-separated question ids")
    ap.add_argument("--write", action="store_true", help="write docs/evaluation_report.md")
    args = ap.parse_args()

    import yaml
    from app.config import get_settings
    from app.db.models import Base, Conversation, Message
    from app.db.session import get_sessionmaker, init_engine
    from app.ingestion.code_tables import load_code_records, load_past_fixes
    from app.ingestion.pipeline import ImportMetadata, import_document
    from app.ingestion.registry import sync_registry
    from app.retrieval.hybrid import Scope, retrieve
    from app.rules.codes import lookup_code
    from app.security.injection import looks_like_injection
    from app.services.chat import answer_turn, notices_for
    from app.services.fixes import find_fixes
    from app.services.query_parser import parse_query

    get_settings.cache_clear()
    engine = init_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = get_sessionmaker()()
    sync_registry(db)

    runtime = None
    embedder = vector_store = None
    if args.llm:
        from app.llm.ollama_client import OllamaEmbedder, OllamaService
        from app.retrieval.vector_store import VectorStore
        from app.services.runtime import Runtime

        svc = OllamaService()
        embedder, vector_store = OllamaEmbedder(svc), VectorStore(get_settings())
        runtime = Runtime(llm=svc, embedder=embedder, vector_store=vector_store)

    import io

    import pandas as pd

    sample = ROOT / "data" / "sample"
    df = pd.read_csv(io.BytesIO((sample / "code_records_dev_sample.csv").read_bytes()), dtype=str)
    for ctype, sub in df.groupby("code_type"):
        src = {"CARC": "X12-CARC", "RARC": "X12-RARC", "GROUP": "X12-OTHER"}[ctype]
        load_code_records(db, sub.to_csv(index=False).encode(), "s.csv", code_type=ctype, version_label="dev-sample", source_id=src,
                          license_status="unknown", verification_status="unverified_dev_sample")
    for path in sorted((sample / "policies").glob("*.md")):
        fm = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
        import_document(db, path.name, path.read_bytes(), ImportMetadata(source_id=fm["source_id"]), embedder=embedder, vector_store=vector_store)
    load_past_fixes(db, (sample / "past_fixes.csv").read_bytes(), "past_fixes.csv", data_origin="synthetic")
    db.commit()

    items = yaml.safe_load((sample / "eval" / "questions.yaml").read_text(encoding="utf-8"))["questions"]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        items = [i for i in items if i["id"] in wanted]

    checks = passed = 0
    failures: list[str] = []
    llm_rows: list[dict] = []

    def check(qid: str, name: str, ok: bool, detail: str = "") -> None:
        nonlocal checks, passed
        checks += 1
        passed += ok
        if not ok:
            failures.append(f"{qid} {name}: {detail}")

    for it in items:
        qid, q = it["id"], it["q"]
        ctx = parse_query(q)
        for k, v in (it.get("expect") or {}).items():
            check(qid, f"parse.{k}", getattr(ctx, k) == v, f"expected {v!r}, got {getattr(ctx, k)!r}")
        codes = [(f"C{i + 1}", lk) for i, lk in enumerate(
            ([lookup_code(db, "GROUP", ctx.group_code)] if ctx.group_code else []) + ([lookup_code(db, "CARC", ctx.carc)] if ctx.carc else [])
            + [lookup_code(db, "RARC", r) for r in ctx.rarcs])]
        fixes = find_fixes(db, ctx, q)
        refs = [m.fix.fix_ref for m in fixes]
        if it.get("fix_top") == "none":
            check(qid, "fixes.none", not fixes, f"got {refs}")
        elif it.get("fix_top"):
            check(qid, "fixes.top3", it["fix_top"] in refs, f"expected {it['fix_top']} in {refs}")
        if it.get("fixes_carc"):
            check(qid, "fixes.same_carc", all(m.fix.carc == it["fixes_carc"] for m in fixes), str([m.fix.carc for m in fixes]))
        scope_codes = ([f"CARC:{ctx.carc}"] if ctx.carc else []) + [f"RARC:{r}" for r in ctx.rarcs] + [f"HCPCS:{p}" for p in ctx.procedure_codes]
        meanings = " ".join(lk.description or "" for _, lk in codes if lk.found and lk.code_type != "GROUP")
        rres = retrieve(db, f"{q} {meanings}", Scope(payer=ctx.payer, plan_type=ctx.plan_type, state=ctx.state, service_date=ctx.service_date,
                                                     codes=scope_codes), embedder=embedder, vector_store=vector_store)
        pols = {e.policy_number for e in rres.evidence}
        for p in it.get("include", []):
            check(qid, f"source.include.{p}", p in pols, f"got {sorted(x for x in pols if x)}")
        for p in it.get("exclude", []):
            check(qid, f"source.exclude.{p}", p not in pols, "was selected")
        for p, eff in (it.get("effective") or {}).items():
            got = {str(e.effective_from) for e in rres.evidence if e.policy_number == p}
            check(qid, f"source.effective.{p}", got == {eff}, f"got {got}")
        if it.get("no_text"):
            check(qid, "source.no_text", not any(it["no_text"] in e.text for e in rres.evidence), "found")
        notices = notices_for(ctx, codes, rres)
        if it.get("notice"):
            check(qid, "notice", any(it["notice"] in n for n in notices), str(notices))
        if it.get("no_notice"):
            check(qid, "no_notice", not any(it["no_notice"] in n for n in notices), str(notices))
        if it.get("injection"):
            check(qid, "injection_flagged", looks_like_injection(q))

        if args.llm:
            conv = Conversation(title="eval", context={})
            db.add(conv)
            db.flush()
            db.add(Message(conversation_id=conv.id, role="user", content=q))
            db.flush()
            db.refresh(conv)
            t0 = time.perf_counter()
            ans = answer_turn(db, conv, q, runtime=runtime)
            secs = time.perf_counter() - t0
            d = ans.details
            cited = {r for r in ["C", "P", "F"] if f"[{r}" in ans.content}
            row = {"id": qid, "mode": d["generation_mode"], "secs": round(secs, 1), "warnings": len(d["warnings"]),
                   "cites_fix": "F" in cited, "fixes": len(d["fixes"]), "cites_source": "P" in cited, "sources": len(d["sources"]),
                   "tps": (d.get("tokens") or {}).get("per_second")}
            llm_rows.append(row)
            check(qid, "llm.used", d["generation_mode"] == "llm", d["generation_mode"])
            if d["fixes"]:
                check(qid, "llm.cites_a_past_fix", row["cites_fix"], "no [F#] citation")
            if d["generation_mode"] == "llm" and any("knowledge base" in n for n in d["notices"]):
                check(qid, "llm.admits_missing_payer_policy", "knowledge base" in ans.content.lower() or "provider manual" in ans.content.lower(),
                      "answer does not say the payer policy is missing")
            print(f"{qid}: {row}")
            db.rollback()

    print(f"\n{passed}/{checks} checks passed across {len(items)} questions")
    for f in failures:
        print("  FAIL", f)

    if args.write:
        lines = ["# Evaluation report", "",
                 f"Generated {dt.datetime.now().isoformat(timespec='seconds')} by `python scripts/evaluate.py{' --llm' if args.llm else ''}`.", "",
                 f"- Questions: {len(items)} synthetic (developer-labelled; not yet reviewed by an RCM analyst)",
                 f"- Checks passed: **{passed}/{checks}**",
                 "- Deterministic checks: question parsing (payer, plan, state, codes, date), past-fix ranking (expected fix in top 3, "
                 "never a different CARC), source applicability (payer, plan, date version, licence, quarantine), and caveat notices."]
        if llm_rows:
            secs = [r["secs"] for r in llm_rows if r["mode"] == "llm"]
            tps = [r["tps"] for r in llm_rows if r["tps"]]
            lines += [f"- Model: {get_settings().ollama_chat_model}; answered by the model: {sum(r['mode'] == 'llm' for r in llm_rows)}/{len(llm_rows)}",
                      f"- Answer time: median {statistics.median(secs):.0f}s, max {max(secs):.0f}s" if secs else "- Answer time: n/a",
                      f"- Generation speed: median {statistics.median(tps):.1f} tokens/s" if tps else "",
                      f"- Answers citing a past fix when one was found: {sum(r['cites_fix'] for r in llm_rows if r['fixes'])}/{sum(1 for r in llm_rows if r['fixes'])}",
                      f"- Answers citing a policy/SOP passage when one was found: {sum(r['cites_source'] for r in llm_rows if r['sources'])}/{sum(1 for r in llm_rows if r['sources'])}",
                      f"- Answers with at least one validator warning (unknown citation, unsourced day count, phone or link): {sum(r['warnings'] > 0 for r in llm_rows)}/{len(llm_rows)}"]
        lines += ["", "## Failures", ""] + ([f"- {f}" for f in failures] or ["None."])
        lines += ["", "## Limits", "",
                  "- Every document, code description and past fix is synthetic. Real payer documents will be harder to retrieve from.",
                  "- Passing checks means the right material reached the model and the right caveats were shown. It does not prove the "
                  "wording of an answer is correct; that needs analyst review."]
        (ROOT / "docs" / "evaluation_report.md").write_text("\n".join(x for x in lines if x is not None) + "\n", encoding="utf-8")
        print("wrote docs/evaluation_report.md")
    sys.exit(0 if not failures else 1)


if __name__ == "__main__":
    main()
