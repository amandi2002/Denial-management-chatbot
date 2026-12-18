"""Knowledge-base CLI.

  python scripts/ingest_sources.py report
  python scripts/ingest_sources.py import FILE --source SYN-DEMO --title "..." --policy-number X --payer "..." \
        --products "Commercial PPO" --jurisdictions TX --effective-from 2025-01-01 [--effective-to ...] [--license permitted] [--dry-run]
  python scripts/ingest_sources.py import-dir DIR --source INTERNAL-SOP        # uses YAML front matter / .meta.yaml sidecars
  python scripts/ingest_sources.py fetch --source CMS-MLN --url https://...  [--execute]   (dry run unless --execute)
  python scripts/ingest_sources.py reindex [--rebuild]
  python scripts/ingest_sources.py codes FILE --type CARC --version 2026-11 --source X12-CARC --license permitted
  python scripts/ingest_sources.py fixes FILE.csv [--replace]     # your team's past fixes (data_origin=internal)
  python scripts/ingest_sources.py delete-version VERSION_ID
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import yaml
from _bootstrap import api_request, backend_running, embed_via_backend, index_handles, init_db


def _meta_for(path: Path, args) -> dict:
    meta: dict = {}
    side = path.with_suffix(path.suffix + ".meta.yaml")
    if side.exists():
        meta.update(yaml.safe_load(side.read_text(encoding="utf-8")) or {})
    for k, v in {"source_id": args.source, "title": getattr(args, "title", None), "policy_number": getattr(args, "policy_number", None),
                 "payer": getattr(args, "payer", None), "products": getattr(args, "products", None),
                 "jurisdictions": getattr(args, "jurisdictions", None), "claim_types": getattr(args, "claim_types", None),
                 "effective_from": getattr(args, "effective_from", None), "effective_to": getattr(args, "effective_to", None),
                 "license_status": getattr(args, "license", None), "source_url": getattr(args, "url", None),
                 "topic": getattr(args, "topic", None), "doc_role": getattr(args, "doc_role", None)}.items():
        if v not in (None, ""):
            meta[k] = v
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("report")
    rp.add_argument("--write", action="store_true", help="also write docs/source_inventory.md")
    for name in ("import", "import-dir"):
        p = sub.add_parser(name)
        p.add_argument("path")
        p.add_argument("--source", required=True)
        p.add_argument("--title")
        p.add_argument("--policy-number")
        p.add_argument("--payer")
        p.add_argument("--products")
        p.add_argument("--jurisdictions")
        p.add_argument("--claim-types")
        p.add_argument("--effective-from")
        p.add_argument("--effective-to")
        p.add_argument("--license", help="importer attestation: permitted | licensed | manual")
        p.add_argument("--url")
        p.add_argument("--topic")
        p.add_argument("--doc-role")
        p.add_argument("--dry-run", action="store_true")
    f = sub.add_parser("fetch")
    f.add_argument("--source", required=True)
    f.add_argument("--url", required=True)
    f.add_argument("--execute", action="store_true", help="actually download (default is dry run)")
    f.add_argument("--effective-from")
    f.add_argument("--title")
    r = sub.add_parser("reindex")
    r.add_argument("--rebuild", action="store_true")
    c = sub.add_parser("codes")
    c.add_argument("path")
    c.add_argument("--type", required=True, choices=["CARC", "RARC", "GROUP"])
    c.add_argument("--version", required=True)
    c.add_argument("--source", required=True)
    c.add_argument("--license", required=True, choices=["permitted", "licensed"])
    c.add_argument("--url")
    fx = sub.add_parser("fixes")
    fx.add_argument("path")
    fx.add_argument("--replace", action="store_true", help="delete previously imported internal fixes first")
    d = sub.add_parser("delete-version")
    d.add_argument("version_id")
    args = ap.parse_args()

    init_db()
    from app.db.session import session_scope
    from app.ingestion.code_tables import load_code_records, load_past_fixes
    from app.ingestion.fetcher import fetch_source_document
    from app.ingestion.pipeline import ImportMetadata, delete_version, import_document, reindex_pending
    from app.ingestion.report import source_report

    needs_index = args.cmd in {"import", "import-dir", "fetch", "reindex", "delete-version"}
    if args.cmd == "reindex" and backend_running():
        if args.rebuild:
            raise SystemExit("--rebuild recreates the collection and needs exclusive access. Stop the backend (start.cmd --stop) and rerun.")
        embed_via_backend()
        return
    if args.cmd == "delete-version" and backend_running():
        print(api_request("DELETE", f"/api/sources/versions/{args.version_id}"))
        return
    embedder, vector_store, via_backend = index_handles() if needs_index else (None, None, False)
    with session_scope() as db:
        if args.cmd == "report":
            rows = source_report(db)
            print(f"{'SOURCE':<20} {'STATE':<16} {'LICENSE':<10} {'DOCS':>4} {'CHUNKS':>6} {'STRUCT':>6}  EFFECTIVE RANGE")
            for row in rows:
                rng = " to ".join(row["effective_range"]) if row["effective_range"] else "-"
                print(f"{row['source_id']:<20} {row['state']:<16} {row['license_status']:<10} {row['documents']:>4} {row['chunks']:>6} "
                      f"{row['structured_records']:>6}  {rng}")
            if args.write:
                _write_inventory(rows)
        elif args.cmd in {"import", "import-dir"}:
            p = Path(args.path)
            files = [p] if args.cmd == "import" else sorted(x for x in p.iterdir() if x.is_file() and not x.name.endswith(".meta.yaml"))
            for fp in files:
                res = import_document(db, fp.name, fp.read_bytes(), ImportMetadata.model_validate(_meta_for(fp, args)),
                                      embedder=embedder, vector_store=vector_store, dry_run=args.dry_run)
                print(json.dumps({"file": fp.name, **res.as_dict()}, default=str))
        elif args.cmd == "fetch":
            meta = ImportMetadata(source_id=args.source, title=args.title,
                                  effective_from=dt.date.fromisoformat(args.effective_from) if args.effective_from else None)
            out = fetch_source_document(db, args.source, args.url, meta, dry_run=not args.execute, embedder=embedder, vector_store=vector_store)
            print(json.dumps({"status": out.status, **out.detail}, default=str, indent=1))
        elif args.cmd == "reindex":
            if not embedder.available():
                print(f"Embedding model '{embedder.name}' not available. Run: ollama pull {embedder.name}")
                return
            counts = reindex_pending(db, embedder, vector_store, rebuild=args.rebuild)
            print(counts)
            if counts.get("failed"):
                from app.db.models import SourceVersion
                from sqlalchemy import select

                for v in db.scalars(select(SourceVersion).where(SourceVersion.embedding_status == "failed")):
                    print(f"  FAILED {v.version_id}: {v.extraction_notes}")
        elif args.cmd == "codes":
            n = load_code_records(db, Path(args.path).read_bytes(), args.path, code_type=args.type, version_label=args.version,
                                  source_id=args.source, license_status=args.license, verification_status="official", source_url=args.url)
            print(f"loaded {n} {args.type} records as version {args.version}")
        elif args.cmd == "fixes":
            n = load_past_fixes(db, Path(args.path).read_bytes(), args.path, data_origin="internal", replace=args.replace)
            print(f"loaded {n} past fix(es)")
        elif args.cmd == "delete-version":
            print("deleted" if delete_version(db, args.version_id, vector_store) else "not found")
    if via_backend and args.cmd in {"import", "import-dir", "fetch"} and not getattr(args, "dry_run", False):
        embed_via_backend()


def _write_inventory(rows: list[dict]) -> None:
    from _bootstrap import ROOT

    out = [
        "# Source inventory", "",
        f"Generated {dt.datetime.now().isoformat(timespec='seconds')} by `python scripts/ingest_sources.py report --write` from the live index.",
        "States: READY = validated documents indexed; MANUAL_REQUIRED = authorized manual upload needed; BLOCKED = license/access not",
        "confirmed (automated ingestion disabled); FAILED / STALE / EMPTY as defined in CLAUDE.md §5.8.", "",
        "| Source | Publisher | Role | License | Method | State | Docs | Chunks | Official structured rows | Effective range | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        rng = " → ".join(r["effective_range"]) if r["effective_range"] else "—"
        notes = (r["notes"] or "").replace("|", "/")
        out.append(f"| [{r['source_id']}]({r['url']}) | {r['publisher']} | {r['doc_role']} | {r['license_status']} | {r['ingestion_method']} | "
                   f"**{r['state']}** | {r['documents']} | {r['chunks']} | {r['structured_records']} | {rng} | {notes} |" if r["url"] else
                   f"| {r['source_id']} | {r['publisher']} | {r['doc_role']} | {r['license_status']} | {r['ingestion_method']} | "
                   f"**{r['state']}** | {r['documents']} | {r['chunks']} | {r['structured_records']} | {rng} | {notes} |")
    ready = [r["source_id"] for r in rows if r["state"] == "READY"]
    out += ["", f"**READY sources:** {', '.join(ready) or 'none'}. All of them contain synthetic or internal SOP fixtures only; "
            "no real payer, CMS or X12 content has been ingested.", "",
            "Code tables: the CARC/RARC/group descriptions currently loaded are an UNVERIFIED development sample "
            "(`data/sample/code_records_dev_sample.csv`), labelled as such in every response."]
    (ROOT / "docs" / "source_inventory.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote docs/source_inventory.md")


if __name__ == "__main__":
    main()
