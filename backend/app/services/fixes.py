"""Search the past-fixes dataset. A past fix is an example of what worked before, never proof of
payer policy, so it is ranked and shown separately from policy evidence."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PastFix
from app.ingestion.textutil import tokenize
from app.retrieval.hybrid import plan_matches
from app.services.query_parser import QueryContext

OUTCOME_LABEL = {"paid": "Paid after fix", "partially_paid": "Partially paid", "upheld": "Denial upheld (fix did not work)", "pending": "Outcome pending"}


@dataclass
class FixMatch:
    ref: str  # F1, F2 ... within one answer
    fix: PastFix
    score: float
    same_payer: bool
    match_reasons: list[str]

    def as_dict(self) -> dict[str, Any]:
        f = self.fix
        return {
            "ref": self.ref, "fix_ref": f.fix_ref, "payer": f.payer, "plan_type": f.plan_type, "state": f.state,
            "group_code": f.group_code, "carc": f.carc, "rarcs": list(f.rarcs or []), "category": f.category,
            "root_cause": f.root_cause, "fix_applied": f.fix_applied, "documents_used": f.documents_used,
            "outcome": f.outcome, "outcome_label": OUTCOME_LABEL.get(f.outcome, f.outcome),
            "resolved_on": f.resolved_on.isoformat() if f.resolved_on else None, "notes": f.notes,
            "data_origin": f.data_origin, "same_payer": self.same_payer, "match_reasons": self.match_reasons,
        }


def find_fixes(db: Session, ctx: QueryContext, question: str, limit: int = 3) -> list[FixMatch]:
    """A fix is a candidate only if it shares the CARC (or, with no CARC given, a RARC or several
    question words). Same payer ranks first; successful fixes rank above failed ones."""
    q_tokens = set(tokenize(question))
    scored: list[FixMatch] = []
    for f in db.scalars(select(PastFix)):
        reasons: list[str] = []
        score = 0.0
        if ctx.carc:
            if (f.carc or "").upper() != ctx.carc.upper():
                continue
            score += 5
            reasons.append(f"same CARC {ctx.carc}")
        shared_rarcs = sorted(set(ctx.rarcs) & {r.upper() for r in f.rarcs or []})
        if shared_rarcs:
            score += 2 * len(shared_rarcs)
            reasons.append(f"same RARC {', '.join(shared_rarcs)}")
        same_payer = bool(ctx.payer and f.payer.lower() == ctx.payer.lower())
        if same_payer:
            score += 4
            reasons.append("same payer")
        if ctx.plan_type and f.plan_type and plan_matches([f.plan_type], ctx.plan_type):
            score += 1.5
            reasons.append("same plan type")
        if ctx.group_code and (f.group_code or "").upper() == ctx.group_code:
            score += 0.5
        text = " ".join(filter(None, [f.root_cause, f.fix_applied, f.category, f.notes]))
        overlap = len(q_tokens & set(tokenize(text)))
        score += min(overlap, 6) * 0.25
        if not ctx.carc and not shared_rarcs and overlap < 3:
            continue
        score += {"paid": 1.0, "partially_paid": 0.5, "pending": 0.0, "upheld": -0.5}.get(f.outcome, 0.0)
        scored.append(FixMatch("", f, round(score, 3), same_payer, reasons))
    scored.sort(key=lambda m: (-m.score, m.fix.fix_ref))
    out = scored[:limit]
    for i, m in enumerate(out):
        m.ref = f"F{i + 1}"
    return out
