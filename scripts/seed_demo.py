"""Seed the local environment with SYNTHETIC development data only.

  python scripts/seed_demo.py    # code dev sample, synthetic policies and SOPs, synthetic past fixes
"""
from __future__ import annotations

import io

from _bootstrap import ROOT, embed_via_backend, index_handles, init_db


def main() -> None:
    init_db()

    import pandas as pd
    import yaml
    from app.db.models import CodeRecord, PastFix
    from app.db.session import session_scope
    from app.ingestion.code_tables import load_code_records, load_past_fixes
    from app.ingestion.pipeline import ImportMetadata, import_document
    from sqlalchemy import func, select

    sample = ROOT / "data" / "sample"
    embedder, vector_store, via_backend = index_handles()
    with session_scope() as db:
        df = pd.read_csv(io.BytesIO((sample / "code_records_dev_sample.csv").read_bytes()), dtype=str)
        total = 0
        for ctype, sub in df.groupby("code_type"):
            src = {"CARC": "X12-CARC", "RARC": "X12-RARC", "GROUP": "X12-OTHER"}[ctype]
            total += load_code_records(db, sub.to_csv(index=False).encode(), "sample.csv", code_type=ctype, version_label="dev-sample",
                                       source_id=src, license_status="unknown", verification_status="unverified_dev_sample")
        print(f"code records (unverified dev sample): {total}")

        for path in sorted((sample / "policies").glob("*.md")):
            fm = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
            res = import_document(db, path.name, path.read_bytes(), ImportMetadata(source_id=fm["source_id"]),
                                  embedder=embedder, vector_store=vector_store)
            print(f"  {path.name}: {res.status} chunks={res.chunks} embedding={res.embedding_status} {'; '.join(res.notes)[:140]}")

        n = load_past_fixes(db, (sample / "past_fixes.csv").read_bytes(), "past_fixes.csv", data_origin="synthetic", replace=True)
        print(f"past fixes (synthetic): {n}; total {db.scalar(select(func.count()).select_from(PastFix))}")
        print(f"code records total: {db.scalar(select(func.count()).select_from(CodeRecord))}")
    if vector_store is not None:
        vector_store.close()
    if via_backend:
        embed_via_backend()


if __name__ == "__main__":
    main()
