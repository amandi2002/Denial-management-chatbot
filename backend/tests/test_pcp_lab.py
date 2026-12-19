"""Laboratory and Family Medicine knowledge package (PCP_and_Lab_Demo_V4), integrated into the regular
stores and chat pipeline. Offline: in-memory SQL and Qdrant, scripted LLM, hashing embedder."""
from __future__ import annotations

import csv
import datetime as dt

import pytest
from sqlalchemy import func, select

from tests.conftest import ROOT, FakeLLM

PKG = ROOT / "PCP_and_Lab_Demo_V4"
pytestmark = pytest.mark.skipif(not (PKG / "Sample_previous_fixes.csv").is_file(), reason="PCP_and_Lab_Demo_V4 package not present")
# The ICD-10-CM release in the package covers service dates 2026-10-01..2027-03-31. Questions without a
# date of service use today's date, so pin one inside the window once the calendar moves past it.
DOS = "" if dt.date.today() <= dt.date(2027, 3, 31) else " DOS 2026-12-19"


def read(name):
    with (PKG / name).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


CASES = {r["fix_ref"]: r for r in read("Sample_previous_fixes.csv")}
LAB_NOTES = {r["Note"] for r in read("Laboratory/Policy_index.csv")}
PCP_NOTES = {r["Note"] for r in read("Family_Medicine/Policy_index.csv")}


@pytest.fixture()
def kb(db):
    import pandas as pd
    from app.ingestion.code_tables import load_code_records
    from app.knowledge import pcp_lab

    df = pd.read_csv(ROOT / "data" / "sample" / "code_records_dev_sample.csv", dtype=str)
    for kind, sub in df.groupby("code_type"):
        load_code_records(db, sub.to_csv(index=False).encode(), "s.csv", code_type=kind, version_label="dev-sample",
                          source_id={"CARC": "X12-CARC", "RARC": "X12-RARC", "GROUP": "X12-OTHER"}[kind], license_status="unknown",
                          verification_status="unverified_dev_sample")
    result = pcp_lab.ingest(db, PKG)
    db.commit()
    assert result["status"] == "loaded", result
    return db


class Ask:
    def __init__(self, db, llm=None):
        from app.db.models import Conversation
        from app.services.runtime import Runtime

        self.db = db
        self.llm = llm or FakeLLM(missing=True)
        self.rt = Runtime(llm=self.llm, embedder=None, vector_store=None)
        self.conv = Conversation(title="t", context={})
        db.add(self.conv)
        db.flush()

    def __call__(self, q, new=False):
        from app.db.models import Conversation, Message
        from app.services.chat import answer_turn

        if new:
            self.conv = Conversation(title="t", context={})
            self.db.add(self.conv)
            self.db.flush()
        self.db.add(Message(conversation_id=self.conv.id, role="user", content=q))
        self.db.flush()
        self.db.refresh(self.conv)
        ans = answer_turn(self.db, self.conv, q + DOS, runtime=self.rt)
        self.db.add(Message(conversation_id=self.conv.id, role="assistant", content=ans.content, details=ans.details))
        self.conv.context = ans.context.to_dict()
        self.db.flush()
        self.last = ans
        return ans.details


def refs(d):
    return {f["fix_ref"] for f in d["fixes"]}


# ------------------------------------------------------------------ ingestion
def test_package_loads_every_store_with_provenance(kb):
    from app.db.models import CodeRecord, PastFix, PolicyNoteLink, ReferenceDocument, SourceVersion

    fixes = list(kb.scalars(select(PastFix)))
    assert len(fixes) == 40 and all(f.data_origin == "synthetic" and "SYNTHETIC" in f.notes for f in fixes)
    assert {f.workflow for f in fixes} == {"Laboratory", "Family medicine"}
    assert sum(f.workflow == "Laboratory" for f in fixes) == 25 and sum(f.setting == "Office lab" for f in fixes) == 3
    count = lambda t: kb.scalar(select(func.count()).select_from(CodeRecord).where(CodeRecord.code_type == t))  # noqa: E731
    assert count("ICD-10-CM") == 19 and count("CPT") + count("HCPCS") == 22 and count("MODIFIER") == 8
    versions = list(kb.scalars(select(SourceVersion).where(SourceVersion.source_id == "PCP-LAB-V4")))
    assert len(versions) == 21 and all(v.doc_role == "policy_summary" and v.license_status == "manual" for v in versions)
    bc03 = next(v for v in versions if v.title.endswith("BC03"))
    assert bc03.payer == "Blue Cross Blue Shield of Texas" and bc03.products == ["Commercial PPO"] and bc03.jurisdictions == ["TX"]
    assert bc03.policy_number == "RPLAB004" and bc03.source_url.startswith("https://www.bcbstx.com/")
    assert "pp. 2, 4" in bc03.access_notes and "Effective 2026-12-04" in bc03.access_notes
    assert all(c.section for v in versions for c in v.chunks)  # page/section reference kept on every chunk
    originals = list(kb.scalars(select(ReferenceDocument)))
    assert len(originals) == 14 and all(o.file_status == "verified" for o in originals)
    assert kb.scalar(select(func.count()).select_from(PolicyNoteLink)) == 21
    assert kb.get(PolicyNoteLink, "BC06").workflows == ["Laboratory"] and kb.get(PolicyNoteLink, "BC04").workflows == ["Family medicine"]


def test_reload_is_incremental_and_never_duplicates(kb):
    from app.db.models import Chunk, PastFix
    from app.knowledge import pcp_lab

    chunks = kb.scalar(select(func.count()).select_from(Chunk))
    again = pcp_lab.ingest(kb, PKG)
    assert again["status"] == "no_change" and again["notes"]["duplicate"] == 21 and again["cases"] == {"new": 0, "updated": 0, "total": 40}
    assert all(v == "unchanged" for v in again["codes"].values())
    assert kb.scalar(select(func.count()).select_from(Chunk)) == chunks and kb.scalar(select(func.count()).select_from(PastFix)) == 40


def test_corrected_summary_replaces_the_earlier_text(kb, tmp_path):
    import shutil

    from app.db.models import SourceVersion
    from app.knowledge import pcp_lab

    copy = tmp_path / "pkg"
    shutil.copytree(PKG, copy, ignore=shutil.ignore_patterns("Originals", "*.pdf"))
    note = copy / "Notes" / "UH05.md"
    note.write_text(note.read_text(encoding="utf-8") + "\nCorrection: check the collection site.\n", encoding="utf-8")
    res = pcp_lab.ingest(kb, copy)
    assert res["notes"]["imported"] == 1 and res["notes"]["replaced"] == 1
    assert res["reference_documents"]["missing"] == 14  # originals not copied: reported, not invented
    uh05 = list(kb.scalars(select(SourceVersion).where(SourceVersion.doc_id.like("%uh05%"))))
    assert len(uh05) == 1 and "Correction" in uh05[0].chunks[-1].text


def test_dense_index_built_with_local_embedder(db, embedder, vector_store):
    from app.db.models import SourceVersion
    from app.knowledge import pcp_lab

    pcp_lab.ingest(db, PKG, embedder=embedder, vector_store=vector_store)
    versions = list(db.scalars(select(SourceVersion).where(SourceVersion.source_id == "PCP-LAB-V4")))
    assert versions and all(v.embedding_status == "done" for v in versions) and vector_store.count() >= 21


def test_column_migration_adds_new_fields_to_an_old_database(tmp_path):
    from app.db import session
    from sqlalchemy import create_engine, inspect, text

    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    eng = create_engine(url)
    with eng.begin() as c:
        # past_fixes as it was before the claim-line columns existed
        c.execute(text("CREATE TABLE past_fixes (id INTEGER PRIMARY KEY, fix_ref VARCHAR(32), payer VARCHAR(100), plan_type VARCHAR(64), "
                       "state VARCHAR(8), group_code VARCHAR(4), carc VARCHAR(8), rarcs JSON, category VARCHAR(64), root_cause TEXT, "
                       "fix_applied TEXT, documents_used TEXT, outcome VARCHAR(32), resolved_on DATE, notes TEXT, data_origin VARCHAR(16), "
                       "created_at DATETIME)"))
        c.execute(text("INSERT INTO past_fixes (fix_ref, payer, root_cause, fix_applied, outcome, data_origin) "
                       "VALUES ('OLD-1', 'Aetna', 'r', 'f', 'paid', 'internal')"))
    eng.dispose()
    try:
        session.init_engine(url)
        session.create_schema()
        cols = {c["name"] for c in inspect(session.get_engine()).get_columns("past_fixes")}
        assert {"procedure", "diagnosis", "workflow", "setting", "linked_note"} <= cols
        with session.get_engine().connect() as c:
            assert c.execute(text("SELECT fix_ref FROM past_fixes")).scalar() == "OLD-1"
    finally:
        session.get_engine().dispose()


# ------------------------------------------------------------------ exact lookups
@pytest.mark.parametrize("row", read("DX_reference.csv"), ids=lambda r: r["dx"])
def test_each_diagnosis_lookup(kb, row):
    d = Ask(kb)(f"What does DX {row['dx']} mean?")
    hit = [c for c in d["codes"] if c["code_type"] == "ICD-10-CM"]
    assert len(hit) == 1 and hit[0]["found"] and hit[0]["description"] == row["description"]
    assert hit[0]["version_label"] == "CMS FY2027 October 2026 release" and row["review"] in hit[0]["notes"]
    assert not d["fixes"]


def test_diagnosis_outside_the_release_window_is_not_described(kb):
    from app.rules.codes import lookup_code

    old = lookup_code(kb, "ICD-10-CM", "E11.65", dt.date(2025, 1, 10))
    assert not old.found and old.description is None and "does not cover 2025-01-10" in old.note
    assert lookup_code(kb, "ICD-10-CM", "E11.65", dt.date(2026, 12, 19)).found
    assert not lookup_code(kb, "ICD-10-CM", "E99.99", dt.date(2026, 12, 19)).found


def test_procedure_and_modifier_labels(kb):
    from app.rules.codes import lookup_code

    a1c = lookup_code(kb, "CPT", "83036")
    assert a1c.found and a1c.description == "HbA1c" and a1c.verification_status == "demo_label" and "Laboratory workflow" in a1c.notes
    assert lookup_code(kb, "HCPCS", "G2211").description == "Office visit complexity add-on"
    m25 = lookup_code(kb, "MODIFIER", "25")
    assert m25.found and "separate, significant" in m25.description and "not an official descriptor" in m25.note


# ------------------------------------------------------------------ previous fixes retrieval
@pytest.mark.parametrize("t", read("Case_questions.csv"), ids=lambda t: t["case"])
def test_every_historical_case_is_retrieved_with_its_evidence(kb, t):
    d = Ask(kb)(t["question"])
    row = CASES[t["case"]]
    expected = {r["fix_ref"] for r in CASES.values() if all(r[k] == row[k] for k in
                ("setting", "payer", "plan_type", "group_code", "carc", "procedure", "dx"))}
    assert refs(d) == expected
    f = next(f for f in d["fixes"] if f["fix_ref"] == t["case"])
    assert f["outcome"] == t["outcome"] and f["data_origin"] == "synthetic"
    assert f["root_cause"] == row["root_cause"] and f["fix_applied"] == row["fix_applied"] and f["documents_used"] == row["documents_used"]
    assert any(r.startswith("same procedure") for r in f["match_reasons"]) and f"same DX {row['dx']}" in f["match_reasons"]
    # the summary linked to the case is shown, and no other payer's document leaks in
    assert t["note"] in [s["title"][-4:] for s in d["sources"]]
    assert all(s["payer"] in (f["payer"], "ANY") for s in d["sources"])
    allowed = LAB_NOTES if row["workflow"] == "Laboratory" else PCP_NOTES
    assert all(s["title"][-4:] in allowed for s in d["sources"] if s["source_id"] == "PCP-LAB-V4")
    assert d["claim_line"]["workflow"] == row["workflow"] and d["claim_line"]["case_search"] == "claim_line"


def test_both_outcomes_shown_side_by_side(kb):
    d = Ask(kb)("BCBS TX PPO. Independent lab. OA-18 on 82947, DX R73.9. Compare prior cases and the evidence reviewed.")
    assert {(f["fix_ref"], f["outcome"]) for f in d["fixes"]} == {("SYN-LAB-BC07", "paid"), ("SYN-LAB-BC11", "upheld")}


def test_all_four_outcome_types_exist_and_are_labelled(kb):
    from app.db.models import PastFix

    assert {f.outcome for f in kb.scalars(select(PastFix))} == {"paid", "partially_paid", "upheld", "pending"}


@pytest.mark.parametrize("q", [
    "Aetna PPO CO-50 83036 E11.65", "UHC Medicare Advantage PPO CO-151 83036 E11.9", "Original Medicare CO-50 83036 E78.5",
    "Original Medicare CO-50 80053 E11.65", "Original Medicare CO-97 83036 E11.65", "BCBS TX HMO CO-151 83036 E11.9",
    "BCBS TX HMO or PPO CO-151 83036 E11.9", "CO-50 83036 E11.65", "Original Medicare CO-50 83036 DX E99.99",
    "Medicare CO-50 83036 DX E11.65", "UHC commercial PPO. Independent lab CO-97 on 99214 DX I10",
])
def test_no_case_from_another_payer_plan_or_line(kb, q):
    d = Ask(kb)(q)
    assert not d["fixes"] and d["notices"]


def test_wrong_service_date_excludes_cases_and_unverified_dx(kb):
    from app.db.models import Conversation
    from app.services.chat import answer_turn
    from app.services.runtime import Runtime

    conv = Conversation(title="t", context={})
    kb.add(conv)
    kb.flush()
    ans = answer_turn(kb, conv, "Original Medicare CO-50 83036 DX E11.65 DOS 2025-01-10", runtime=Runtime(FakeLLM(missing=True), None, None))
    assert not ans.details["fixes"] and not ans.details["sources"]  # summaries take effect 2026-12-19
    assert any("not verified for this date" in n for n in ans.details["notices"])


def test_billing_setting_separates_lab_cases(kb):
    ask = Ask(kb)
    assert refs(ask("UHC commercial PPO. Independent lab CO-4 on 80053 DX E78.5", new=True)) == {"SYN-LAB-UH13"}
    assert refs(ask("UHC commercial PPO. Office lab CO-4 on 80053 DX E78.5", new=True)) == {"SYN-LAB-UH08"}
    assert refs(ask("UHC commercial PPO. CO-4 on 80053 DX E78.5", new=True)) == {"SYN-LAB-UH08", "SYN-LAB-UH13"}


def test_lab_and_pcp_questions_use_their_own_workflow_evidence(kb):
    ask = Ask(kb)
    lab = ask("UHC commercial PPO. Independent lab. CO-97 on 82947, DX R73.9.", new=True)
    pcp = ask("UHC commercial PPO. PCP office. CO-50 on 99213, DX E03.9.", new=True)
    assert lab["claim_line"]["workflow"] == "Laboratory" and pcp["claim_line"]["workflow"] == "Family medicine"
    assert {s["title"][-4:] for s in lab["sources"] if s["source_id"] == "PCP-LAB-V4"} <= LAB_NOTES
    assert {s["title"][-4:] for s in pcp["sources"] if s["source_id"] == "PCP-LAB-V4"} <= PCP_NOTES
    assert all(f["workflow"] == "Laboratory" for f in lab["fixes"]) and all(f["workflow"] == "Family medicine" for f in pcp["fixes"])


# ------------------------------------------------------------------ conversation behaviour
def test_follow_up_keeps_the_claim_and_changes_only_the_diagnosis(kb):
    ask = Ask(kb)
    assert refs(ask("Original Medicare. Independent lab. CO-50 on 83036, DX E11.65. Compare prior cases.")) == {"SYN-LAB-MC02"}
    d = ask("What if the documented DX was E11.9 instead?")
    assert refs(d) == {"SYN-LAB-MC01"} and d["context"]["payer"] == "Medicare" and d["context"]["procedure_codes"] == ["83036"]
    assert d["context"]["diagnosis_codes"] == ["E11.9"] and d["context"]["setting"] == "Independent lab"
    assert refs(ask("What evidence was reviewed?")) == {"SYN-LAB-MC01"}
    # a new claim line does not inherit the previous line's diagnosis or setting
    d = ask("BCBS TX PPO CO-151 on 83036")
    assert d["context"]["diagnosis_codes"] == [] and d["context"]["setting"] is None
    assert any("DX missing" in n for n in d["notices"])


def test_history_is_dropped_when_the_claim_line_changes(kb):
    llm = FakeLLM(["first", "second", "third"])
    ask = Ask(kb, llm)
    ask("Original Medicare. Independent lab. CO-50 on 83036, DX E11.65.")
    ask("What documents do I need?")
    assert [m["role"] for m in llm.calls[1]["messages"]] == ["system", "user", "assistant", "user"]
    ask("What if the documented DX was E11.9 instead?")
    assert [m["role"] for m in llm.calls[2]["messages"]] == ["system", "user"]


def test_unsupported_payer_gets_no_invented_policy_or_case(kb):
    d = Ask(kb)("Aetna PPO. Independent lab. CO-50 on 83036, DX E11.65. What does the payer policy say?")
    assert not d["fixes"] and not any(s["payer"] not in ("ANY", "Aetna") for s in d["sources"])
    assert any("No Aetna PPO policy is in the knowledge base" in n for n in d["notices"])


def test_unsupported_topic_returns_no_policy(kb):
    d = Ask(kb)("BCBS TX PPO. What is the timely filing limit for a corrected claim?")
    assert not d["fixes"]
    assert all(s["source_id"] != "PCP-LAB-V4" or s["payer"] == "Blue Cross Blue Shield of Texas" for s in d["sources"])


# ------------------------------------------------------------------ answer content
def test_prompt_labels_evidence_types_and_answer_lists_sources(kb):
    llm = FakeLLM(["### Denial explanation\nNot medically necessary [C2].\n### Similar previous fixes\nSynthetic case [F1]."])
    ask = Ask(kb, llm)
    ask("Original Medicare. Independent lab. CO-50 on 83036, DX E11.65.")
    prompt = llm.calls[0]["messages"][-1]["content"]
    system = llm.calls[0]["messages"][0]["content"]
    assert "### CPT, DX and modifier review" in system and "Never recommend changing a diagnosis" in system
    assert "Never suggest writing, changing or back-dating documentation" in system
    assert "independent summary of official payer guidance" in prompt and "SYNTHETIC example (fictional)" in prompt
    assert "ICD-10-CM E11.65: Type 2 diabetes mellitus with hyperglycemia" in prompt
    assert 'CPT 83036 is labelled "HbA1c" in this knowledge base' in prompt
    content = ask.last.content
    assert content.startswith("### Denial explanation") and "### Sources and references" in content
    assert "**Official payer guidance (independent summaries; the original document is linked)**" in content
    assert "**Previous fixes — synthetic historical examples (fictional, not payer policy)**" in content
    assert "SYN-LAB-MC02 — paid after fix" in content and "https://www.cms.gov/" in content


def test_placeholder_citations_are_removed_and_flagged():
    from app.services.chat import validate_answer

    text, warnings = validate_answer("Confirm in Aetna documents [Rule 4]. None found [F#]. See [P1].", {"P1"}, "")
    assert "[Rule 4]" not in text and "[F#]" not in text and "[P1]" in text
    assert any("placeholder citation" in w for w in warnings)


def test_summary_reference_shows_publisher_pages_not_file_pages(kb):
    d = Ask(kb)("Original Medicare. Independent lab. CO-50 on 83036, DX E11.65.")
    mc03 = next(s for s in d["sources"] if s["title"].endswith("MC03"))
    assert mc03["page_or_section"] == "§ NCD 190.21 | printed pp. 1622, 1646"


def test_model_unavailable_still_shows_records(kb):
    d = Ask(kb)("UHC commercial PPO. PCP office. CO-97 on 99214, DX I10. With a preventive visit.")
    assert d["generation_mode"] == "fallback" and refs(d) == {"SYN-FM-UH01", "SYN-FM-UH02"}
    assert {f["outcome"] for f in d["fixes"]} == {"partially_paid", "upheld"}


# ------------------------------------------------------------------ parser
@pytest.mark.parametrize("text,expected", [
    ("UHC commercial PPO 83036 CO-151 DX E1065", {"plan_type": "PPO", "procedure_codes": ["83036"], "diagnosis_codes": ["E10.65"]}),
    ("Original Medicare CO-4 on 81003, DX N39.0", {"plan_type": "Original Medicare FFS", "rarcs": [], "diagnosis_codes": ["N39.0"]}),
    ("BCBS TX PPO 99214-25 CO-97 DX: I10, E78.5", {"modifiers": ["25"], "diagnosis_codes": ["I10", "E78.5"]}),
    ("office lab 81002 modifier QW", {"setting": "Office lab", "modifiers": ["QW"], "procedure_codes": ["81002"]}),
    ("Medicare CO-50 83036", {"payer": "Medicare", "plan_type": None}),
])
def test_parser_claim_line_fields(text, expected):
    from app.services.query_parser import parse_query

    c = parse_query(text)
    for k, v in expected.items():
        assert getattr(c, k) == v, (k, getattr(c, k))


# ------------------------------------------------------------------ API
def test_catalog_and_reference_endpoints(kb):
    from app.main import create_app
    from app.services.runtime import Runtime, set_runtime
    from fastapi.testclient import TestClient

    set_runtime(Runtime(FakeLLM(), None, None))
    try:
        with TestClient(create_app()) as c:
            cat = c.get("/api/knowledge/catalog").json()
            wf = {w["key"]: w for w in cat["workflows"]}
            assert wf["Laboratory"]["cases"] == 25 and wf["Family medicine"]["cases"] == 15
            assert wf["Laboratory"]["settings"] == {"Independent lab": 22, "Office lab": 3}
            assert len({c["code"] for w in wf.values() for c in w["codes"]}) == 22
            assert sum(len(s["cases"]) for w in wf.values() for s in w["scenarios"]) == 40
            assert len(cat["diagnoses"]) == 19 and len(cat["modifiers"]) == 8 and cat["suggested"]
            refs_ = c.get("/api/knowledge/references").json()
            assert len(refs_) == 14 and all(r["file_status"] == "verified" for r in refs_)
            assert c.get("/api/codes/ICD-10-CM/E11.9").json()["description"] == "Type 2 diabetes mellitus without complications"
    finally:
        set_runtime(None)
