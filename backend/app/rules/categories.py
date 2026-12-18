"""Deterministic mapping from adjustment codes to CANDIDATE denial categories.

A CARC/RARC alone is never proof of the root cause: these are hypotheses that tell the
analyst where to look, and they are always labelled as such.
"""
from __future__ import annotations

CARC_CATEGORY_HINTS: dict[str, list[str]] = {
    "4": ["invalid_coding_or_modifier"],
    "5": ["invalid_coding_or_modifier"],
    "11": ["invalid_coding_or_modifier", "medical_necessity_noncovered"],
    "16": ["missing_records_or_fields"],
    "18": ["duplicate_claim"],
    "22": ["eligibility_coverage_cob"],
    "24": ["eligibility_coverage_cob"],
    "26": ["eligibility_coverage_cob"],
    "27": ["eligibility_coverage_cob"],
    "29": ["timely_filing"],
    "31": ["eligibility_coverage_cob"],
    "45": ["fee_schedule_underpayment"],
    "50": ["medical_necessity_noncovered"],
    "96": ["medical_necessity_noncovered", "payer_specific_restriction"],
    "97": ["bundling_ncci"],
    "109": ["eligibility_coverage_cob"],
    "119": ["payer_specific_restriction"],
    "151": ["units_mue", "medical_necessity_noncovered"],
    "167": ["medical_necessity_noncovered"],
    "170": ["credentialing_enrollment"],
    "185": ["credentialing_enrollment"],
    "197": ["authorization_referral"],
    "198": ["authorization_referral"],
    "204": ["medical_necessity_noncovered", "eligibility_coverage_cob"],
    "236": ["bundling_ncci", "invalid_coding_or_modifier"],
    "242": ["credentialing_enrollment"],
    "252": ["missing_records_or_fields"],
    "B7": ["credentialing_enrollment"],
    "B15": ["authorization_referral"],
}
RARC_CATEGORY_HINTS: dict[str, list[str]] = {
    "M127": ["missing_records_or_fields"],
    "N290": ["missing_records_or_fields"],
    "MA130": ["missing_records_or_fields"],
    "M51": ["invalid_coding_or_modifier"],
    "N54": ["authorization_referral"],
    "N362": ["units_mue"],
    "M80": ["bundling_ncci"],
    "N20": ["bundling_ncci"],
    "N130": ["payer_specific_restriction", "medical_necessity_noncovered"],
    "MA04": ["eligibility_coverage_cob"],
    "N115": ["medical_necessity_noncovered"],
}
# Patient responsibility amounts are not denials by themselves.
COST_SHARE_CARCS = {"1", "2", "3", "66"}
# Contractual adjustment (CO-45) is usually expected; flag only underpayment questions.
EXPECTED_CONTRACTUAL = {("CO", "45")}


def candidate_categories(adjustments: list[tuple[str | None, str | None, list[str]]]) -> list[str]:
    """adjustments: list of (group, carc, rarcs). Returns ordered unique candidate categories."""
    out: list[str] = []
    is_routine = lambda g, c: (c in COST_SHARE_CARCS and (g or "").upper() == "PR") or ((g or "").upper(), c) in EXPECTED_CONTRACTUAL  # noqa: E731
    has_denial = any(c and not is_routine(g, c) for g, c, _ in adjustments)
    for group, carc, rarcs in adjustments:
        if carc and carc in COST_SHARE_CARCS and (group or "").upper() == "PR":
            continue
        if has_denial and carc and ((group or "").upper(), carc) in EXPECTED_CONTRACTUAL:
            continue  # routine contractual adjustment alongside a real denial is not the denial reason
        for cat in CARC_CATEGORY_HINTS.get((carc or "").upper(), []):
            if cat not in out:
                out.append(cat)
        for r in rarcs or []:
            for cat in RARC_CATEGORY_HINTS.get(r.upper(), []):
                if cat not in out:
                    out.append(cat)
    return out or ["unresolved_unknown"]
