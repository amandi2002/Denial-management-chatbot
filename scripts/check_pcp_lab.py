"""Run the supplied PCP_and_Lab_Demo_V4/checks.py against the INTEGRATED chat pipeline.

  python scripts/check_pcp_lab.py

Offline and isolated: an in-memory database and a temporary data folder, no model, no vector index,
no web server. The package is loaded with the same loader the backend uses at startup, then the
supplied checks run against app.services.chat.answer_turn (the function behind /api/chat).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "PCP_and_Lab_Demo_V4"


def main() -> int:
    if not (PACKAGE / "checks.py").is_file():
        print(f"Package not found: {PACKAGE}")
        return 2
    tmp = tempfile.mkdtemp(prefix="pcp_lab_check_")
    os.environ.update(DATABASE_URL="sqlite:///:memory:", DATA_ROOT=tmp, QDRANT_MODE="memory", ALLOW_REAL_PHI="false",
                      ALLOW_EXTERNAL_LLM="false", LOAD_KNOWLEDGE_PACKAGES="false")
    sys.path.insert(0, str(ROOT / "backend"))
    import pandas as pd
    from app.config import get_settings

    get_settings.cache_clear()
    from app.db.session import create_schema, init_engine, session_scope
    from app.ingestion.code_tables import load_code_records
    from app.ingestion.registry import sync_registry
    from app.knowledge import pcp_lab
    from app.services.chat import answer_turn

    init_engine("sqlite:///:memory:")
    create_schema()
    with session_scope() as db:
        sync_registry(db)
        # The repository's UNVERIFIED example denial tables, as the package's own launcher used.
        df = pd.read_csv(ROOT / "data" / "sample" / "code_records_dev_sample.csv", dtype=str)
        for kind, sub in df.groupby("code_type"):
            load_code_records(db, sub.to_csv(index=False).encode(), "dev.csv", code_type=kind, version_label="dev-sample",
                              source_id={"CARC": "X12-CARC", "RARC": "X12-RARC", "GROUP": "X12-OTHER"}[kind],
                              license_status="unknown", verification_status="unverified_dev_sample")
        result = pcp_lab.ingest(db, PACKAGE)
        print(f"package load: {result['status']}; notes {result['notes']}; cases {result['cases']}; "
              f"originals {result['reference_documents']}")
        if result["status"] == "failed":
            return 1
    sys.path.insert(0, str(PACKAGE))
    from checks import verify  # the supplied checks, unchanged

    verify(answer_turn, session_scope, PACKAGE)
    print("All supplied V4 checks passed against the integrated pipeline.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
