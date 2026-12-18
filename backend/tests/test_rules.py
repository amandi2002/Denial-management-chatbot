import datetime as dt

from app.rules.categories import candidate_categories
from app.rules.codes import lookup_code

from tests.conftest import seed_kb


def test_code_lookup_exact_and_labeled(db):
    seed_kb(db, policies=[], fixes=False)
    lk = lookup_code(db, "CARC", "197", dt.date(2026, 3, 10))
    assert lk.found and "authorization" in lk.description.lower()
    assert lk.verification_status == "unverified_dev_sample" and "UNVERIFIED" in lk.note
    missing = lookup_code(db, "CARC", "999")
    assert not missing.found and "not in the loaded code tables" in missing.note
    assert lookup_code(db, "rarc", "n54").found  # case-insensitive input, exact match


def test_candidate_categories_are_hints():
    assert candidate_categories([("CO", "197", ["N54"])]) == ["authorization_referral"]
    assert candidate_categories([("PR", "2", [])]) == ["unresolved_unknown"]  # cost share is not a denial
    assert "bundling_ncci" in candidate_categories([("CO", "236", ["M80"])])
    assert candidate_categories([("CO", "777", [])]) == ["unresolved_unknown"]
