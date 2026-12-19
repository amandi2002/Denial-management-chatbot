"""Local V4 adapter. Run in its own Python process, never inside the normal server."""
import argparse
import csv
import datetime as dt
import os
import re
import shutil
import socket
import subprocess
import sys
from contextvars import ContextVar
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if not (ROOT / "backend/app/services/chat.py").exists():
    raise SystemExit("Place PCP_and_Lab_Demo_V4 beside start.cmd in the chatbot repository.")
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT)
# Dedicated local storage, even when the repository has another .env configured.
os.environ.update(DATABASE_URL="sqlite:///./data/local/pcp_lab_demo_v4/demo.sqlite",
                  DATA_ROOT="./data/local/pcp_lab_demo_v4", QDRANT_MODE="local",
                  QDRANT_PATH="./data/local/pcp_lab_demo_v4/vectors",
                  API_HOST="127.0.0.1", API_PORT="8000",
                  ALLOW_REAL_PHI="false", ALLOW_EXTERNAL_LLM="false")

from sqlalchemy import select
from app.config import get_settings, assert_local_llm
from app.db.models import PastFix, SourceVersion, Chunk
from app.db.session import init_engine, create_schema, session_scope
from app.ingestion.registry import sync_registry
from app.ingestion.code_tables import load_past_fixes, load_code_records
from app.ingestion.pipeline import ImportMetadata, import_document, reindex_pending
from app.services import chat
from app.services.fixes import FixMatch
from app.services.query_parser import parse_query, QueryContext
from app.services.runtime import get_runtime, set_runtime
from app.retrieval.hybrid import eligible_versions, _item
from app.rules.codes import CodeLookup
from app.api import chat as chat_api
from app.main import app


def read_csv(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


DX = {r["dx"]: r for r in read_csv("DX_reference.csv")}
CASES = {r["fix_ref"]: r for r in read_csv("Sample_previous_fixes.csv")}
LAB_NOTES = {r["Note"] for r in read_csv("Laboratory/Policy_index.csv")}
PCP_NOTES = {r["Note"] for r in read_csv("Family_Medicine/Policy_index.csv")}
LAB_CODES = {r["code"] for r in read_csv("Laboratory/Codes.csv")}
PCP_CODES = {r["code"] for r in read_csv("Family_Medicine/Codes.csv")}
TURN = ContextVar("demo_claim")
base_answer, base_codes = chat.answer_turn, chat._codes
base_search, base_notices = chat.retrieve, chat.notices_for
base_line = chat._fix_line
base_prompt = chat.build_prompt
base_fallback = chat.fallback_answer


def seed(offline=False):
    import pandas as pd
    s = get_settings()
    assert_local_llm(s)
    if s.local_dir.parent != CHECK_ROOT or s.allow_real_phi or s.allow_external_llm:
        raise RuntimeError("Unexpected demo environment")
    init_engine()
    create_schema()
    codes = pd.read_csv(ROOT / "data/sample/code_records_dev_sample.csv", dtype=str)
    with session_scope() as db:
        sync_registry(db)
        for kind, subset in codes.groupby("code_type"):
            source = {"CARC": "X12-CARC", "RARC": "X12-RARC", "GROUP": "X12-OTHER"}[kind]
            load_code_records(db, subset.to_csv(index=False).encode(), "dev.csv", code_type=kind,
                              version_label="dev-sample", source_id=source, license_status="unknown",
                              verification_status="unverified_dev_sample")
        for path in sorted((HERE / "Notes").glob("*.md")):
            result = import_document(db, path.name, path.read_bytes(), ImportMetadata(source_id="INTERNAL-SOP"))
            if result.status not in ("duplicate", "imported"):
                raise ValueError((path.name, result.status, result.notes))
        data = HERE / "Sample_previous_fixes.csv"
        n = load_past_fixes(db, data.read_bytes(), data.name, data_origin="synthetic", replace=False)
        print(f"{len(CASES)} example cases ({n} new), {len(DX)} DX codes. No real claims.", flush=True)
    if not offline:
        rt = get_runtime()
        if rt.embedder.available():
            with session_scope() as db:
                print("Embedding the demo notes locally...", flush=True)
                print(reindex_pending(db, rt.embedder, rt.vector_store))
        else:
            print("BGE-M3 unavailable. Keyword and exact-code retrieval remain available.")


# Only the current synchronous API request / streaming worker sees this context.
def diagnosis(text):
    hits = re.findall(r"(?<![A-Z0-9])([A-Z]\d[0-9A-Z](?:\.[A-Z0-9]{1,4})?)(?![A-Z0-9])", text.upper())
    return list(dict.fromkeys(v for v in hits if v in DX or "." in v or
                              re.search(r"\b(?:DX|ICD-?10(?:-CM)?)\s*[:=]?\s*"+re.escape(v)+r"\b",text,re.I)))


def select_cases(db, ctx, claim):
    # Missing or conflicting claim keys never fall back to a paid example from another payer.
    if not ctx.payer or not ctx.carc or not ctx.procedure_codes or not claim["valid_date"] or len(claim["dx"])>1:
        return []
    if ctx.payer == "Medicare":
        if ctx.plan_type or not claim["original"]:
            return []
    elif ctx.plan_type != "PPO":
        return []
    result = []
    for f in db.scalars(select(PastFix).where(PastFix.payer == ctx.payer, PastFix.carc == ctx.carc,
                                               PastFix.data_origin == "synthetic")):
        row = CASES.get(f.fix_ref)
        if not row or f.root_cause != row["root_cause"] or f.fix_applied != row["fix_applied"]:
            continue
        if claim["setting"] and row["setting"] != claim["setting"]:
            continue
        if f.plan_type != (ctx.plan_type or "Original Medicare FFS"):
            continue
        if (ctx.group_code and f.group_code != ctx.group_code) or (ctx.state and f.state and ctx.state != f.state):
            continue
        if row["procedure"] not in ctx.procedure_codes or (claim["dx"] and row["dx"] not in claim["dx"]):
            continue
        if ctx.service_date and f.resolved_on and f.resolved_on > ctx.service_date:
            continue
        why = [row["setting"]+" example", "same payer and plan", f"CARC {ctx.carc}", "procedure "+row["procedure"]]
        why.append("DX "+row["dx"] if claim["dx"] else "diagnosis unspecified")
        result.append(FixMatch("", f, float(len(why)), True, why))
    result.sort(key=lambda m: m.fix.fix_ref)
    for i, match in enumerate(result[:3],1):
        match.ref = "F"+str(i)
    return result[:3]


def code_lookup(db, ctx):
    rows = base_codes(db,ctx)
    for dx in TURN.get()["dx"]:
        row = DX.get(dx) if TURN.get()["valid_date"] else None
        lookup = CodeLookup("ICD-10-CM",dx,bool(row),row["description"] if row else None,
                     verification_status="official" if row else "not_found",
                     version_label="FY2027 October release", source_url=row["source"] if row else None,
                     note="CMS FY 2027 • October release. Verify the record and encounter purpose." if row else "Outside the 19-code demo or release window.")
        rows.append((f"C{len(rows)+1}",lookup))
    return rows


def evidence_only(ctx,codes,rres,fixes,reason):
    # The demo UI already shows each history card with its source and outcome.
    original=base_fallback(ctx,codes,rres,[],reason)
    return "Local model unavailable. Showing matched records only.\n"+original.partition("\n")[2]


def build_demo_prompt(question,ctx,codes,rres,fixes,max_chars):
    denial=[(k,v) for k,v in codes if v.code_type!="ICD-10-CM"]
    text=base_prompt(question,ctx,denial,rres,fixes,max_chars)
    extra=[]
    for k,v in codes:
        if v.code_type=="ICD-10-CM":
            value=(v.description+". "+DX[v.code]["review"]) if v.found else "Not verified for this date or outside this set. Do not infer the diagnosis."
            extra.append(f"[{k}] ICD-10-CM {v.code} — {value}")
    if extra:
        text+="\nDIAGNOSIS REFERENCE (CMS FY 2027, October edition) WITH DEMO REVIEW NOTES:\n"+"\n".join(extra)
    return text.replace("PAST FIXES FROM THIS TEAM:", "SYNTHETIC PRIOR CASES FOR DEMONSTRATION:")


def search(db, query, scope, **kwargs):
    result = base_search(db,query,scope,**kwargs)
    # The links are review aids. A note must still pass the original eligibility and quarantine filters.
    ids = {CASES[m.fix.fix_ref]["note_id"] for m in TURN.get()["matches"]}
    valid = TURN.get()["note_set"]
    if valid:
        result.evidence = [e for e in result.evidence if e.title[-4:] in valid]
        for i,e in enumerate(result.evidence,1):
            e.ref=f"P{i}"
    if not ids:
        return result
    allowed, _, stale, _ = eligible_versions(db,scope)
    pinned = []
    for v in allowed:
        if v.source_id != "INTERNAL-SOP" or v.title[-4:] not in ids or v.payer != scope.payer:
            continue
        for chunk in db.scalars(select(Chunk).where(Chunk.version_id==v.version_id)):
            if not chunk.injection_suspected:
                pinned.append(_item("",chunk,v,1.0,["related demo note"],v.version_id in stale))
    linked = {e.chunk_id for e in pinned}
    result.evidence = (pinned+[e for e in result.evidence if e.chunk_id not in linked])[:4]
    for i,e in enumerate(result.evidence,1):
        e.ref=f"P{i}"
    return result


def notices(ctx,codes,result):
    info=TURN.get()
    out = base_notices(ctx,[(k,l) for k,l in codes if l.code_type!="ICD-10-CM"],result)
    if info["original"]:
        out=[x for x in out if not x.startswith("Plan type not given")]
    feedback = []
    if not info["valid_date"]:
        feedback.append("Outside the demo DX release window. Verify the service-date edition.")
    elif info["dx"]:
        if len(info["dx"])>1:
            feedback.append("Use one line diagnosis for this case comparison.")
        feedback.append(" • ".join(f"{d} — "+(DX[d]["description"] if d in DX else "outside this demo list") for d in info["dx"]))
    if info["matches"]:
        labels={"paid":"paid","upheld":"denial upheld","pending":"pending","partially_paid":"partially paid"}
        feedback.append("Synthetic history • "+" | ".join(m.fix.fix_ref+" — "+labels[m.fix.outcome] for m in info["matches"]))
        if not info["dx"]:
            feedback.append("DX missing. These examples match the payer, procedure and denial only. Confirm the diagnosis.")
    elif ctx.carc:
        feedback.append("No matching demo case. Check payer, PPO or Original Medicare, procedure, denial and DX.")
    return feedback+out


def answer(db,conv,question,*,runtime,emit=None):
    # The upstream parser excludes plan names followed directly by numbers (e.g. POS 11).
    # A five-character service after PPO/HMO still refers to a plan.
    question=re.sub(r"\b(PPO|HMO|EPO|HDHP)\s+(?=\d{5}\b)",r"\1. ",question,flags=re.I)
    # Normalize explicitly labelled compact ICD-10-CM forms before parsing remittance codes.
    compact={d.replace(".",""):d for d in DX}
    question=re.sub(r"\b(DX|ICD-?10(?:-CM)?)\s*[:=]?\s*([A-Z]\d[A-Z0-9]{2,5})\b",
                    lambda m: "DX "+compact.get(m[2].upper(),m[2].upper()),question,flags=re.I)
    previous = next((m.details or {} for m in reversed(conv.messages) if m.role=="assistant"),{})
    current = parse_query(question)
    ctx = current.merged_onto(QueryContext.from_dict(conv.context))
    plans = set(re.findall(r"\b(?:HMO|PPO|EPO|HDHP)\b",question.upper()))
    if ("Medicare Advantage" in (ctx.plan_type or "") and ctx.payer == "Medicare") or len(plans)>1 or (re.search(r"\bOriginal Medicare\b",question,re.I) and
                         (plans or re.search(r"Medicare Advantage",question,re.I))):
        msg="Please confirm a single payer and plan. This demo covers commercial PPO and Original Medicare only."
        detail={"context":{}, "codes":[],"fixes":[],"sources":[],"notices":[msg],"warnings":[],
                "generation_mode":"fallback","model":None,"timings":{"total_ms":0}}
        if emit:
            emit("context",detail)
        return chat.ChatAnswer(msg,detail,None,0,QueryContext())
    dx = diagnosis(question)
    if not dx and re.search(r"\bDX\s*[:=]?\s*[A-Z]\d",question,re.I):
        dx=["unrecognized"]
    if not dx and not (current.payer or current.procedure_codes or current.carc):
        dx=previous.get("demo_dx",[])
    original=bool(re.search(r"\b(?:original medicare|medicare (?:ffs|part b|fee-for-service))\b",question,re.I)) or (
        not current.payer and not current.plan_type and previous.get("demo_original",False))
    dos=ctx.service_date or dt.date(2026,12,19)
    info={"dx":dx,"original":original,"valid_date":dt.date(2026,10,1)<=dos<=dt.date(2027,3,31)}
    setting = None
    if re.search(r"\bindependent lab(?:oratory)?\b",question,re.I):
        setting="Independent lab"
    elif re.search(r"\b(?:in[- ]office|office|physician office) lab(?:oratory)?\b",question,re.I):
        setting="Office lab"
    elif re.search(r"\bPCP office\b",question,re.I):
        setting="PCP office"
    elif not (current.payer or current.procedure_codes or current.carc):
        setting=previous.get("demo_setting")
    procs=set(ctx.procedure_codes)
    info["setting"]=setting
    info["note_set"]=LAB_NOTES if procs and procs<=LAB_CODES else PCP_NOTES if procs and procs<=PCP_CODES else None
    info["matches"]=select_cases(db,ctx,info)
    token=TURN.set(info)
    try:
        ans=base_answer(db,conv,question,runtime=runtime,emit=emit)
        ans.details.update(demo_dx=dx,demo_original=original,demo_setting=setting)
        return ans
    finally:
        TURN.reset(token)


# Bind inside this demo process only. Both REST and streamed API turns call chat_api.answer_turn.
chat_api.answer_turn=answer
chat._codes=code_lookup
chat.build_prompt=build_demo_prompt
chat.fallback_answer=evidence_only
chat.retrieve=search
chat.find_fixes=lambda *args,**kwargs: TURN.get()["matches"]
chat.notices_for=notices
chat._fix_line=lambda m,ctx: base_line(m,ctx)+" Billing setting: "+CASES[m.fix.fix_ref]["setting"]+". Evidence reviewed: "+(m.fix.documents_used or "not listed")+"."
chat._history=lambda *args,**kwargs: []  # use structured context only, never stale case narratives
chat.SYSTEM_PROMPT += """
The prior cases in this demo are fictional. Label them synthetic. Mention case ID, evidence and outcome.
Show conflicting outcomes side by side if present. Never infer coverage from a diagnosis or case.
If there is no match, say so. Do not invent an outcome for a pending case.
ICD-10-CM entries describe diagnoses. They do not establish that any patient has that condition."""


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",action="store_true",help="Run case retrieval checks without Ollama or a web server")
    parser.add_argument("--backend-only",action="store_true")
    opts=parser.parse_args()
    if opts.check:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            from app.config import get_settings
            s=get_settings()
            s.database_url="sqlite:///:memory:"
            # Check mode never opens the vector index. Isolate raw note snapshots as well.
            global CHECK_ROOT
            CHECK_ROOT=Path(tmp)
            s.data_root=tmp
            seed(offline=True)
            from checks import verify
            verify(answer,session_scope,HERE)
        return
    import uvicorn
    for port in ([8000] if opts.backend_only else [8000,5173]):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1",port))==0:
                raise SystemExit(f"Port {port} is busy. Stop the normal app before starting the separate demo.")
    vite=ROOT/"frontend/node_modules/vite/bin/vite.js"
    if not opts.backend_only and (not shutil.which("node") or not vite.is_file()):
        raise SystemExit("Run the repository frontend setup first (npm install inside frontend).")
    seed()
    ui=None
    try:
        if not opts.backend_only:
            ui=subprocess.Popen([shutil.which("node"),str(HERE / "demo_ui.mjs")],cwd=ROOT/"frontend")
            print("Open http://127.0.0.1:5173 when the API is ready. Stop with Ctrl+C.")
        uvicorn.run(app,host="127.0.0.1",port=8000,access_log=False)
    finally:
        if ui and ui.poll() is None:
            ui.terminate()
            ui.wait(timeout=10)
        set_runtime(None)


CHECK_ROOT = ROOT / "data/local/pcp_lab_demo_v4"
if __name__=="__main__":
    main()
