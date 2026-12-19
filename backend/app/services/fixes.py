"""Search the past-fixes dataset. A past fix is an example of what worked before, never proof of
payer policy, so it is ranked and shown separately from policy evidence.

Two kinds of rows:
- claim-line cases (procedure set, e.g. the Laboratory / Family Medicine package): matched EXACTLY on
  payer, plan, CARC, procedure and diagnosis, and on setting, group code and state when the analyst
  gives them. Missing or conflicting keys return no case rather than a case from another payer/plan.
- free-text fixes (no procedure): ranked by CARC, RARC, payer, plan and shared words.
"""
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
            "procedure": f.procedure, "diagnosis": f.diagnosis, "modifiers": list(f.modifiers or []), "workflow": f.workflow,
            "setting": f.setting, "service": f.service, "linked_note": f.linked_note,
        }


@dataclass
class CaseSearch:
    matches: list[FixMatch]
    mode: str  # claim_line | keyword
    notices: list[str]


def claim_line_procedures(db: Session) -> set[str]:
    return {p for (p,) in db.execute(select(PastFix.procedure).where(PastFix.procedure.is_not(None)).distinct())}


def search_fixes(db: Session, ctx: QueryContext, question: str, limit: int = 3, *, dx_verified: bool = True,
                 ambiguous_plan: bool = False) -> CaseSearch:
    """Claim-line matching when the question names a procedure that has claim-line cases; keyword
    ranking of free-text fixes otherwise."""
    if set(ctx.procedure_codes) & claim_line_procedures(db):
        return _match_claim_line(db, ctx, limit, dx_verified=dx_verified, ambiguous_plan=ambiguous_plan)
    return CaseSearch(find_fixes(db, ctx, question, limit), "keyword", [])


def _match_claim_line(db: Session, ctx: QueryContext, limit: int, *, dx_verified: bool, ambiguous_plan: bool) -> CaseSearch:
    missing = [label for label, ok in (("payer", ctx.payer), ("plan", ctx.plan_type), ("denial code (e.g. CO-50)", ctx.carc)) if not ok]
    if ambiguous_plan:
        return CaseSearch([], "claim_line", ["More than one plan was named. Confirm a single payer and plan (for example BCBS TX PPO, "
                                             "UHC commercial PPO or Original Medicare) to compare previous fixes."])
    if missing:
        hint = (" For Medicare, say Original Medicare (fee-for-service) or name the Medicare Advantage plan."
                if ctx.payer == "Medicare" and not ctx.plan_type else "")
        return CaseSearch([], "claim_line", [f"Previous fixes are compared only for a complete claim line. Add the {', '.join(missing)}.{hint}"])
    if len(ctx.diagnosis_codes) > 1:
        return CaseSearch([], "claim_line", ["Use one diagnosis for the disputed line to compare previous fixes."])
    if not dx_verified:
        return CaseSearch([], "claim_line", ["The diagnosis is not verified for this date of service, so previous fixes were not compared."])
    dx = ctx.diagnosis_codes[0] if ctx.diagnosis_codes else None
    out: list[FixMatch] = []
    rows = db.scalars(select(PastFix).where(PastFix.procedure.in_(ctx.procedure_codes), PastFix.carc == ctx.carc.upper())
                      .order_by(PastFix.fix_ref))
    for f in rows:
        if f.payer.lower() != ctx.payer.lower() or (f.plan_type or "").lower() != ctx.plan_type.lower():
            continue
        if ctx.setting and f.setting != ctx.setting:
            continue
        if ctx.group_code and (f.group_code or "").upper() != ctx.group_code:
            continue
        if ctx.state and f.state and f.state.upper() != ctx.state.upper():
            continue
        if dx and (f.diagnosis or "").upper() != dx:
            continue
        if ctx.service_date and f.resolved_on and f.resolved_on > ctx.service_date:
            continue  # an outcome recorded after the claim's service date was not known for that claim
        reasons = [f"{f.setting} case" if f.setting else "setting not recorded", f"same payer and plan ({f.plan_type})",
                   f"same denial {ctx.group_code + '-' if ctx.group_code else 'CARC '}{ctx.carc}", f"same procedure {f.procedure}",
                   f"same DX {f.diagnosis}" if dx else "diagnosis not given (broader comparison)"]
        if f.workflow:
            reasons.append(f"{f.workflow} workflow")
        shared_mods = sorted(set(ctx.modifiers) & {m.upper() for m in f.modifiers or []})
        if shared_mods:
            reasons.append(f"same modifier {', '.join(shared_mods)}")
        shared_rarcs = sorted(set(ctx.rarcs) & {r.upper() for r in f.rarcs or []})
        if shared_rarcs:
            reasons.append(f"same RARC {', '.join(shared_rarcs)}")
        out.append(FixMatch("", f, float(len(reasons)), True, reasons))
    out = out[:limit]
    for i, m in enumerate(out):
        m.ref = f"F{i + 1}"
    notices = []
    if not out:
        notices.append("No previous fix matches this payer, plan, setting, procedure, denial code and diagnosis. Nothing is inferred from other cases.")
    elif not dx:
        notices.append("DX missing. These previous fixes match the payer, plan, procedure and denial only. Confirm the diagnosis on the line.")
    return CaseSearch(out, "claim_line", notices)


def find_fixes(db: Session, ctx: QueryContext, question: str, limit: int = 3) -> list[FixMatch]:
    """A fix is a candidate only if it shares the CARC (or, with no CARC given, a RARC or several
    question words). Same payer ranks first; successful fixes rank above failed ones."""
    q_tokens = set(tokenize(question))
    scored: list[FixMatch] = []
    for f in db.scalars(select(PastFix).where(PastFix.procedure.is_(None))):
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
