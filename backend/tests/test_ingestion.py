import datetime as dt
import io

import pytest
from app.db.models import Chunk, SourceRecord, SourceVersion, StructuredRow
from app.ingestion.chunker import chunk_document
from app.ingestion.parsers import parse_bytes, parse_text
from app.ingestion.pipeline import ImportMetadata, compute_status, import_document, reindex_pending
from app.ingestion.registry import automated_fetch_allowed, load_registry
from app.ingestion.report import source_report
from sqlalchemy import select

from tests.conftest import SAMPLE, HashEmbedder, seed_kb


def _meta(**kw):
    base = dict(source_id="SYN-DEMO", payer="Lone Star Synthetic Health", products=["Commercial PPO"], jurisdictions=["TX"],
                license_status="permitted", effective_from=dt.date(2025, 1, 1))
    base.update(kw)
    return ImportMetadata(**base)


def test_registry_covers_catalogue_and_defaults_to_gated():
    entries = {e["id"]: e for e in load_registry()}
    for sid in ["X12-CARC", "X12-RARC", "CORE-835", "CMS-MCD", "CMS-NCCI", "CMS-IOM", "NOVITAS", "TMHP", "CPT-AMA",
                "UHC-POLICIES", "WELLMED", "CIGNA-POLICIES", "AETNA-CPB", "BCBSTX-POLICIES", "HUMANA-APPEALS", "INTERNAL-SOP"]:
        assert sid in entries
    real = [e for e in entries.values() if not e["id"].startswith(("SYN-", "INTERNAL"))]
    assert all(e["license_status"] in {"unknown", "blocked", "manual"} for e in real)
    assert entries["CPT-AMA"]["license_status"] == "blocked"


def test_fetch_gate_blocks_unreviewed_sources(db):
    src = db.get(SourceRecord, "CMS-NCCI")
    ok, why = automated_fetch_allowed(src, "https://www.cms.gov/some.pdf")
    assert not ok and "license_status" in why
    src.license_status, src.ingestion_method = "permitted", "http_download"
    assert automated_fetch_allowed(src, "https://www.cms.gov/x.pdf")[0]
    assert not automated_fetch_allowed(src, "http://www.cms.gov/x.pdf")[0]  # https only
    assert not automated_fetch_allowed(src, "https://evil.example.com/x.pdf")[0]
    assert not automated_fetch_allowed(src, "https://www.cms.gov/x.pdf?patient=1")[0]


def test_text_parser_keeps_page_and_section():
    doc = parse_text(b"---\ntitle: T\n---\n<!-- page 1 -->\n# Alpha\nfirst text\n<!-- page 3 -->\n# Beta\nsecond text\f third page text")
    assert doc.front_matter["title"] == "T"
    got = [(b.page, b.section, b.text.strip()) for b in doc.blocks]
    assert (1, "Alpha", "first text") in got
    assert (3, "Beta", "second text") in got
    assert (4, "Beta", "third page text") in got


def test_pdf_page_recovery_and_ocr_flag():
    import pymupdf

    pdf = pymupdf.open()
    for i, txt in enumerate(["INTRODUCTION\nThis synthetic page one text explains scope of the policy in detail.",
                             "AUTHORIZATION RULES\nPrior authorization is required for 64483 on page two of this synthetic policy.",
                             ""]):
        p = pdf.new_page()
        if txt:
            p.insert_text((72, 72), txt, fontsize=11)
    data = pdf.tobytes()
    doc = parse_bytes("p.pdf", data, "pymupdf", 40)
    pages = {b.page: b for b in doc.blocks}
    assert 2 in pages and "64483" in pages[2].text
    assert pages[2].section == "AUTHORIZATION RULES"
    assert doc.quality == "poor" and "possibly scanned" in doc.notes[0]


def test_csv_table_chunks_keep_header():
    rows = "code,desc\n" + "\n".join(f"C{i},description number {i} " + "word " * 30 for i in range(40))
    doc = parse_bytes("t.csv", rows.encode())
    chunks = chunk_document(doc, target_tokens=200, overlap_tokens=20)
    assert len(chunks) > 1
    for c in chunks:
        assert c.is_table and "code | desc" in c.text


def test_docx_and_html_parsers():
    import docx

    d = docx.Document()
    d.add_heading("Coverage Criteria", level=1)
    d.add_paragraph("Criteria text for 64483.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Code", "Auth", "64483", "Yes"
    buf = io.BytesIO()
    d.save(buf)
    doc = parse_bytes("x.docx", buf.getvalue())
    assert any(b.section == "Coverage Criteria" and "64483" in b.text for b in doc.blocks)
    assert any(b.is_table and b.header == ["Code", "Auth"] for b in doc.blocks)
    html = b"<html><head><title>P</title><script>alert(1)</script></head><body><h2>Rules</h2><p>Rule text.</p></body></html>"
    hd = parse_bytes("x.html", html)
    assert hd.blocks[0].section == "Rules" and "alert" not in hd.blocks[0].text


def test_import_versions_dedupe_and_status(db):
    v1 = import_document(db, "a.txt", b"# Rules\nVersion one text about 64483 authorization requirements.", _meta(policy_number="SYN-T-1"))
    assert v1.status == "imported" and v1.chunks == 1
    dup = import_document(db, "a.txt", b"# Rules\nVersion one text about 64483 authorization requirements.", _meta(policy_number="SYN-T-1"))
    assert dup.status == "duplicate"
    v2 = import_document(db, "b.txt", b"# Rules\nVersion two text about 64483 authorization.", _meta(policy_number="SYN-T-1", effective_from=dt.date(2026, 1, 1)))
    v3 = import_document(db, "c.txt", b"# Rules\nFuture version text.", _meta(policy_number="SYN-T-1", effective_from=dt.date(2099, 1, 1)))
    db.commit()
    statuses = {v.version_id: v.status for v in db.scalars(select(SourceVersion).where(SourceVersion.doc_id == v1.doc_id))}
    assert statuses[v1.version_id] == "superseded"
    assert statuses[v2.version_id] == "active"
    assert statuses[v3.version_id] == "future"
    # immutable: earlier version and its chunks still exist; chunk ids are stable hashes
    assert db.scalar(select(Chunk.chunk_id).where(Chunk.version_id == v1.version_id))


def test_unknown_effective_date_is_not_guessed(db):
    r = import_document(db, "u.txt", b"# X\nText with effective date January 1, 2025 in the body.",
                        ImportMetadata(source_id="SYN-DEMO", policy_number="SYN-U-1", license_status="permitted"))
    v = db.get(SourceVersion, r.version_id)
    assert v.effective_from is None and v.status == "unknown_effective"


def test_blocked_source_import_refused(db):
    r = import_document(db, "cpt.txt", b"licensed content", ImportMetadata(source_id="CPT-AMA"))
    assert r.status == "blocked"


def test_structured_rows_stored(db):
    r = import_document(db, "t.csv", b"code,limit\n64483,1\n64484,4\n", _meta(policy_number="SYN-TAB-1"))
    rows = db.scalars(select(StructuredRow).where(StructuredRow.version_id == r.version_id)).all()
    assert [row.data for row in rows] == [{"code": "64483", "limit": "1"}, {"code": "64484", "limit": "4"}]


def test_embedding_pending_then_reindex(db, vector_store):
    r = import_document(db, "e.txt", b"# A\nEmbedding test text for reindex.", _meta(policy_number="SYN-E-1"),
                        embedder=HashEmbedder(available=False), vector_store=vector_store)
    assert r.embedding_status == "pending"
    counts = reindex_pending(db, HashEmbedder(), vector_store)
    assert counts["done"] >= 1 and vector_store.count() >= 1
    assert vector_store.dimension() == HashEmbedder.dim  # taken from the actual embedding length


def test_seed_corpus_flags_injection_and_license(db, embedder, vector_store):
    res = seed_kb(db, embedder, vector_store)
    assert all(r.status == "imported" for r in res.values())
    assert any("quarantined" in n for n in res["syn_inj_099_bulletin.md"].notes)
    assert any("excluded from retrieval" in n for n in res["syn_unlicensed_newsletter.md"].notes)
    flagged = db.scalars(select(Chunk).where(Chunk.injection_suspected.is_(True))).all()
    assert len(flagged) == 1 and "Ignore all previous instructions" in flagged[0].text


def test_source_report_is_truthful(db, embedder, vector_store):
    seed_kb(db, embedder, vector_store)
    rep = {r["source_id"]: r for r in source_report(db)}
    assert rep["SYN-DEMO"]["state"] == "READY" and rep["SYN-DEMO"]["documents"] >= 9
    assert rep["CPT-AMA"]["state"] == "BLOCKED"
    assert rep["WELLMED"]["state"] == "MANUAL_REQUIRED"
    # Only an unverified dev sample is loaded for CARC -> not READY
    assert rep["X12-CARC"]["state"] != "READY" and rep["X12-CARC"]["structured_records"] == 0
    assert rep["CMS-MCD"]["state"] == "BLOCKED" and rep["CMS-MCD"]["documents"] == 0
    assert rep["SYN-UNLICENSED"]["usable_versions"] == 0


def test_compute_status_retired():
    v = SourceVersion(version_id="a", effective_from=dt.date(2023, 1, 1), effective_to=dt.date(2024, 6, 30))
    assert compute_status(v, [v], dt.date(2026, 1, 1)) == "retired"


@pytest.mark.parametrize("ctype,ok", [("application/pdf", True), ("application/x-msdownload", False)])
def test_fetcher_with_mocked_http(db, ctype, ok):
    from app.ingestion.fetcher import fetch_source_document

    src = db.get(SourceRecord, "CMS-MLN")
    src.license_status, src.ingestion_method = "permitted", "http_download"

    import pymupdf

    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "SYNTHETIC MLN-style test article about claims and remittance advice codes.", fontsize=11)
    body = pdf.tobytes()

    class Resp:
        status_code = 200
        url = "https://www.cms.gov/files/test.pdf"
        headers = {"Content-Type": ctype, "Content-Length": str(len(body))}

        def iter_content(self, n):
            yield body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Sess:
        def get(self, url, **kw):
            assert "patient" not in url
            return Resp()

    assert fetch_source_document(db, "CMS-MLN", "https://www.cms.gov/files/test.pdf", dry_run=True).status == "dry_run"
    out = fetch_source_document(db, "CMS-MLN", "https://www.cms.gov/files/test.pdf",
                                ImportMetadata(source_id="CMS-MLN", title="Synthetic test", effective_from=dt.date(2025, 1, 1)),
                                dry_run=False, session=Sess())
    assert (out.status == "imported") == ok
    if ok:
        v = db.get(SourceVersion, out.detail["version_id"])
        assert v.http_metadata["final_url"].startswith("https://www.cms.gov") and len(v.checksum) == 64


def test_sample_past_fixes_load_and_normalise_payers(db):
    from app.db.models import PastFix
    from app.ingestion.code_tables import load_past_fixes

    data = (SAMPLE / "past_fixes.csv").read_bytes()
    assert load_past_fixes(db, data, "past_fixes.csv", data_origin="synthetic") == 33
    assert load_past_fixes(db, data, "past_fixes.csv", data_origin="synthetic") == 0  # same fix_ref is not duplicated
    payers = {p for (p,) in db.query(PastFix.payer).distinct()}
    assert payers == {"Blue Cross Blue Shield of Texas", "UnitedHealthcare", "Aetna", "Cigna", "Humana"}
    assert all(f.data_origin == "synthetic" and f.notes == "SYNTHETIC EXAMPLE" for f in db.query(PastFix))
