"""Hybrid retrieval over the policy knowledge base: applicability filters FIRST, then dense +
BM25 + exact-code ranking, fused with reciprocal rank fusion."""
from __future__ import annotations

import datetime as dt
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_app_config
from app.db.models import Chunk, SourceRecord, SourceVersion, utcnow
from app.ingestion.pipeline import LICENSE_OK_FOR_RETRIEVAL
from app.ingestion.textutil import extract_codes
from app.retrieval.lexical import get_lexical_index
from app.services.query_parser import canonical_payer


@dataclass
class Scope:
    payer: str | None = None
    plan_type: str | None = None
    state: str | None = None
    service_date: dt.date | None = None  # None = use documents in force today
    codes: list[str] = field(default_factory=list)  # normalized e.g. CARC:197, HCPCS:64483


@dataclass
class EvidenceItem:
    ref: str
    chunk_id: str
    text: str
    section: str | None
    page_start: int | None
    page_end: int | None
    version_id: str
    doc_id: str
    source_id: str
    title: str
    policy_number: str | None
    effective_from: dt.date | None
    effective_to: dt.date | None
    doc_role: str
    payer: str
    products: list[str]
    jurisdictions: list[str]
    url: str
    topic: str | None
    score: float
    matched_by: list[str]
    stale: bool = False

    @property
    def page_or_section(self) -> str:
        parts = []
        # A summary's own page numbers are meaningless; its section names the publisher's pages.
        if self.page_start and not (self.doc_role == "policy_summary" and self.section):
            parts.append(f"p. {self.page_start}" if self.page_start == self.page_end or not self.page_end else f"pp. {self.page_start}-{self.page_end}")
        if self.section:
            parts.append(f"§ {self.section}")
        return ", ".join(parts) or "n/a"

    @property
    def scope(self) -> str:
        prods = ", ".join(self.products) if self.products else "ANY"
        jur = ", ".join(self.jurisdictions) if self.jurisdictions else "ANY"
        eff = f"{self.effective_from or 'unknown'} to {self.effective_to or 'open'}"
        return f"payer {self.payer}; plan {prods}; state {jur}; effective {eff}"


@dataclass
class RetrievalResult:
    evidence: list[EvidenceItem]
    excluded: list[str]
    conflicts: list[str]
    dense_used: bool
    eligible_chunks: int
    reference_date: dt.date
    date_assumed: bool
    notes: list[str] = field(default_factory=list)


_GOV = re.compile(r"\b(medicare|medicaid)\b", re.I)


def plan_matches(doc_products: list[str] | None, plan_type: str | None) -> bool | None:
    """True/False, or None when the question does not name a plan (applicability unconfirmed)."""
    vals = [v for v in (doc_products or ["ANY"])]
    if any(v.upper() == "ANY" for v in vals):
        return True
    if not plan_type:
        return None
    want = plan_type.lower()
    for v in vals:
        lv = v.lower()
        # "PPO" matches "Commercial PPO" but a plain commercial plan type never matches a Medicare/Medicaid product.
        if want == lv or (want in lv and not (_GOV.search(lv) and not _GOV.search(want))):
            return True
        # A more specific claim plan matches a broader document product of the same program
        # ("Original Medicare FFS" claim, "Original Medicare" document), never across programs.
        if lv in want and _GOV.search(lv) and _GOV.search(want) and "advantage" not in want and "advantage" not in lv:
            return True
    return False


def _same_payer(doc_payer: str, payer: str) -> bool:
    return (canonical_payer(doc_payer) or doc_payer).lower() == (canonical_payer(payer) or payer).lower()


def eligible_versions(db: Session, scope: Scope, today: dt.date | None = None) -> tuple[list[SourceVersion], list[str], set[str], dt.date]:
    """Apply licence, payer, plan, state and date filters. Returns (eligible versions, exclusion
    reasons, stale version ids, reference date)."""
    today = today or dt.date.today()
    ref_date = scope.service_date or today
    stale_days = int(get_app_config().get("ingestion", {}).get("stale_after_days", 120))
    sources = {s.source_id: s for s in db.scalars(select(SourceRecord))}
    excluded: list[str] = []
    stale: set[str] = set()
    candidates: list[SourceVersion] = []

    for v in db.scalars(select(SourceVersion)):
        label = f"{v.title} [{v.policy_number or v.doc_id}]"
        if v.license_status not in LICENSE_OK_FOR_RETRIEVAL:
            excluded.append(f"{label}: licence/access not confirmed ({v.license_status})")
            continue
        if v.payer and v.payer.upper() != "ANY":
            if not scope.payer:
                excluded.append(f"{label}: specific to {v.payer}, but no payer was named")
                continue
            if not _same_payer(v.payer, scope.payer):
                continue  # other payers' documents are simply not relevant; not worth listing
        if plan_matches(v.products, scope.plan_type) is False:
            excluded.append(f"{label}: plan {', '.join(v.products)} does not match {scope.plan_type}")
            continue
        jur = [j.upper() for j in (v.jurisdictions or ["ANY"])]
        if scope.state and "ANY" not in jur and scope.state.upper() not in jur:
            excluded.append(f"{label}: state {', '.join(jur)} does not match {scope.state}")
            continue
        candidates.append(v)

    # Per document, the latest version in force on the reference date.
    by_doc: dict[str, list[SourceVersion]] = defaultdict(list)
    for v in candidates:
        by_doc[v.doc_id].append(v)
    eligible: list[SourceVersion] = []
    for vs in by_doc.values():
        for v in vs:
            if v.effective_from is None:
                excluded.append(f"{v.title} [{v.policy_number or v.doc_id}]: effective date unknown; not used")
        dated = [v for v in vs if v.effective_from is not None]
        in_force = [v for v in dated if v.effective_from <= ref_date and (v.effective_to is None or v.effective_to >= ref_date)]
        if in_force:
            eligible.append(max(in_force, key=lambda v: v.effective_from))
        else:
            for v in dated:
                why = "not yet effective" if v.effective_from > ref_date else "expired"
                excluded.append(f"{v.title} [{v.policy_number or v.doc_id}] effective {v.effective_from}"
                                f"{' to ' + str(v.effective_to) if v.effective_to else ''}: {why} on {ref_date}")
    for v in eligible:
        src = sources.get(v.source_id)
        if src and src.schedule != "none" and v.retrieved_at and (utcnow() - v.retrieved_at).days > stale_days:
            stale.add(v.version_id)
    return eligible, excluded, stale, ref_date


def _rrf(rank_lists: list[list[str]], k: int) -> dict[str, float]:
    scores: dict[str, float] = defaultdict(float)
    for lst in rank_lists:
        for rank, cid in enumerate(lst):
            scores[cid] += 1.0 / (k + rank + 1)
    return scores


def retrieve(db: Session, query: str, scope: Scope, *, embedder: Any = None, vector_store: Any = None,
             max_chunks: int | None = None, today: dt.date | None = None) -> RetrievalResult:
    cfg = get_app_config().get("retrieval", {})
    k_dense = int(cfg.get("dense_candidates", 16))
    k_lex = int(cfg.get("lexical_candidates", 16))
    rrf_k = int(cfg.get("rrf_k", 60))
    max_chunks = max_chunks or int(cfg.get("max_evidence_chunks", 4))

    versions, excluded, stale, ref_date = eligible_versions(db, scope, today)
    vmap = {v.version_id: v for v in versions}
    chunks = list(db.scalars(select(Chunk).where(Chunk.version_id.in_(list(vmap))))) if vmap else []
    for c in chunks:
        if c.injection_suspected:
            excluded.append(f"{vmap[c.version_id].title} passage {c.ordinal}: quarantined (instruction-like text in document)")
    chunks = [c for c in chunks if not c.injection_suspected]
    cmap = {c.chunk_id: c for c in chunks}
    allowed = set(cmap)
    notes: list[str] = []

    query_codes = set(extract_codes(query)) | set(scope.codes)
    rank_lists: list[list[str]] = []
    matched: dict[str, set[str]] = defaultdict(set)

    # Candidate depth scales with the eligible pool, so a small pool does not put every chunk in every list.
    depth = max(3, math.ceil(len(allowed) / 3))
    k_lex, k_dense = min(k_lex, depth), min(k_dense, depth)
    lex_floor = float(cfg.get("lexical_relative_floor", 0.2))
    dense_margin = float(cfg.get("dense_margin", 0.12))
    keep_ratio = float(cfg.get("min_relative_score", 0.5))
    per_doc_cap = int(cfg.get("max_chunks_per_document", 3))

    lex = get_lexical_index(db).search(f"{query} {' '.join(c.split(':', 1)[1] for c in query_codes)}", allowed, len(allowed))
    if lex:
        top = lex[0][1]
        lex = [(c, sc) for c, sc in lex if sc >= lex_floor * top][:k_lex]
    rank_lists.append([c for c, _ in lex])
    for c, _ in lex:
        matched[c].add("lexical")

    exact = sorted(((cid, len(query_codes & set(c.codes))) for cid, c in cmap.items() if query_codes & set(c.codes)), key=lambda x: -x[1])
    rank_lists.append([c for c, _ in exact[:k_lex]])
    for c, _ in exact[:k_lex]:
        matched[c].add("exact_code")

    dense_used = False
    if embedder is not None and vector_store is not None and allowed:
        try:
            if embedder.available() and vector_store.count() > 0:
                qv = embedder.embed([query])[0]
                dense = vector_store.search(qv, list(allowed), len(allowed))
                if dense:
                    best = dense[0][1]
                    dense = [(c, sc) for c, sc in dense if sc >= best - dense_margin][:k_dense]
                rank_lists.append([c for c, _ in dense])
                for c, _ in dense:
                    matched[c].add("dense")
                dense_used = True
            else:
                notes.append("Semantic search skipped (embedding model or vector index unavailable); keyword and exact-code search only.")
        except Exception as exc:
            notes.append(f"Semantic search failed ({type(exc).__name__}); keyword and exact-code search only.")

    fused = _rrf(rank_lists, rrf_k)
    ordered = sorted(fused.items(), key=lambda x: -x[1])
    selected: list[EvidenceItem] = []
    per_doc: dict[str, int] = defaultdict(int)
    best_score = ordered[0][1] if ordered else 0.0
    for cid, score in ordered:
        if score < keep_ratio * best_score:
            continue
        c = cmap[cid]
        if per_doc[c.doc_id] >= per_doc_cap:
            continue
        v = vmap[c.version_id]
        per_doc[c.doc_id] += 1
        selected.append(_item(f"P{len(selected) + 1}", c, v, round(score, 5), sorted(matched[cid]), v.version_id in stale))
        if len(selected) >= max_chunks:
            break

    conflicts = detect_conflicts(versions, selected)
    if conflicts:
        # A conflict can only be judged if a passage from each conflicting document is in front of the reader.
        topics = {e.topic for e in selected if e.topic}
        shown = {e.doc_id for e in selected}
        conflicting = {v.doc_id for v in versions if v.topic in topics and v.doc_role in {"plan_policy", "governing_rule"}} - shown
        for cid, score in ordered:
            c = cmap[cid]
            if c.doc_id in conflicting:
                conflicting.discard(c.doc_id)
                v = vmap[c.version_id]
                selected.append(_item(f"P{len(selected) + 1}", c, v, round(score, 5), sorted(matched[cid] | {"conflict"}), v.version_id in stale))
    for e in selected:
        if e.stale:
            conflicts.append(f"{e.title} [{e.policy_number or e.doc_id}] snapshot is stale; check the current version before relying on it.")
    return RetrievalResult(selected, sorted(set(excluded)), conflicts, dense_used, len(allowed), ref_date, scope.service_date is None, notes)


def _item(ref: str, c: Chunk, v: SourceVersion, score: float, matched_by: list[str], stale: bool) -> EvidenceItem:
    return EvidenceItem(
        ref=ref, chunk_id=c.chunk_id, text=c.text, section=c.section, page_start=c.page_start, page_end=c.page_end,
        version_id=v.version_id, doc_id=v.doc_id, source_id=v.source_id, title=v.title, policy_number=v.policy_number,
        effective_from=v.effective_from, effective_to=v.effective_to, doc_role=v.doc_role, payer=v.payer,
        products=list(v.products or []), jurisdictions=list(v.jurisdictions or []), url=v.source_url or "",
        topic=v.topic, score=score, matched_by=matched_by, stale=stale,
    )


def days_pattern(days: int) -> re.Pattern[str]:
    """Matches the wording of a time limit, e.g. '120 days', '120 calendar days', '120-day'."""
    return re.compile(rf"\b{int(days)}[\s-]*(?:calendar |business |working )?days?\b", re.I)


def detect_conflicts(eligible: list[SourceVersion], selected: list[EvidenceItem]) -> list[str]:
    """Two different applicable payer documents on the same topic = a conflict to surface, not to resolve."""
    topics = {e.topic for e in selected if e.topic}
    out = []
    for t in topics:
        docs = {(v.doc_id, v.title, v.policy_number) for v in eligible if v.topic == t and v.doc_role in {"plan_policy", "governing_rule"}}
        payers = {v.payer for v in eligible if v.topic == t}
        if len(docs) > 1 and len(payers) == 1:
            names = "; ".join(f"{title} [{pn or d}]" for d, title, pn in sorted(docs))
            out.append(f"More than one document addresses '{t}' for this payer: {names}. Compare them before acting.")
    return out
