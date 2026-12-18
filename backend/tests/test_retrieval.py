import datetime as dt
from collections import Counter

from app.retrieval.hybrid import Scope, plan_matches, retrieve

PAYER = "Lone Star Synthetic Health"


def _scope(**kw):
    base = dict(payer=PAYER, plan_type="PPO", state="TX", service_date=dt.date(2026, 2, 4))
    base.update(kw)
    return Scope(**base)


def test_service_date_selects_version_in_force(seeded, embedder, vector_store):
    r26 = retrieve(seeded, "prior authorization 64483 CARC 197", _scope(), embedder=embedder, vector_store=vector_store)
    auth26 = [e for e in r26.evidence if e.policy_number == "SYN-AUTH-001"]
    assert auth26 and all(e.effective_from == dt.date(2026, 1, 1) for e in auth26)
    r25 = retrieve(seeded, "prior authorization 64483 CARC 197", _scope(service_date=dt.date(2025, 5, 1)), embedder=embedder, vector_store=vector_store)
    auth25 = [e for e in r25.evidence if e.policy_number == "SYN-AUTH-001"]
    assert auth25 and all(e.effective_from == dt.date(2025, 1, 1) for e in auth25)


def test_no_date_uses_documents_in_force_today(seeded):
    r = retrieve(seeded, "prior authorization 64483 CARC 197", _scope(service_date=None), today=dt.date(2026, 12, 18))
    assert r.date_assumed and r.reference_date == dt.date(2026, 12, 18)
    assert {e.effective_from for e in r.evidence if e.policy_number == "SYN-AUTH-001"} == {dt.date(2026, 1, 1)}


def test_page_and_section_recovered(seeded):
    r = retrieve(seeded, "claims without authorization corrected claim authorization number", _scope())
    e = next(e for e in r.evidence if e.section and e.section.startswith("3."))
    assert e.page_start == 2 and "p. 2" in e.page_or_section and "3. Claims Without Authorization" in e.page_or_section


def test_other_payers_and_plans_excluded(seeded):
    r = retrieve(seeded, "prior authorization epidural 64483", _scope(payer="Gulf Coast Synthetic Care", plan_type="HMO"))
    assert r.evidence and all(e.payer in {"Gulf Coast Synthetic Care", "ANY"} for e in r.evidence)
    ma = retrieve(seeded, "prior authorization referral specialist pain management 64483", _scope(plan_type="Medicare Advantage HMO"))
    assert all("Commercial PPO" not in e.products for e in ma.evidence)
    assert any(e.policy_number == "SYN-MA-007" for e in ma.evidence)


def test_plan_type_matching():
    assert plan_matches(["Commercial PPO"], "PPO") is True
    assert plan_matches(["Medicare Advantage HMO"], "HMO") is False  # a commercial plan type never matches a Medicare product
    assert plan_matches(["Medicare Advantage HMO"], "Medicare Advantage") is True
    assert plan_matches(["Commercial PPO"], None) is None
    assert plan_matches(["ANY"], "HMO") is True


def test_no_payer_means_only_general_documents(seeded):
    r = retrieve(seeded, "prior authorization 64483", Scope(service_date=dt.date(2026, 2, 4)))
    assert r.evidence and all(e.payer == "ANY" for e in r.evidence)
    assert any("no payer was named" in x for x in r.excluded)


def test_payer_alias_matches_canonical_name(seeded):
    r = retrieve(seeded, "prior authorization 64483", _scope(payer="LSSH"))
    assert any(e.payer == PAYER for e in r.evidence)


def test_future_and_retired_policies_not_applied(seeded):
    fut = retrieve(seeded, "MRI lumbar 72148 site of care", _scope(service_date=dt.date(2026, 6, 1)))
    assert not any(e.policy_number == "SYN-IMG-020" for e in fut.evidence)
    assert any("not yet effective" in x and "SYN-IMG-020" in x for x in fut.excluded)
    ret = retrieve(seeded, "physical therapy visit limit 97110 CARC 119", _scope(service_date=dt.date(2025, 3, 1)))
    assert not any(e.policy_number == "SYN-PT-003" for e in ret.evidence)
    assert any("expired" in x and "SYN-PT-003" in x for x in ret.excluded)
    old = retrieve(seeded, "physical therapy visit limit 97110 CARC 119", _scope(service_date=dt.date(2024, 3, 1)))
    assert any(e.policy_number == "SYN-PT-003" for e in old.evidence)


def test_unlicensed_and_injected_content_never_selected(seeded):
    r = retrieve(seeded, "authorization denials CARC 197 64483 overturned appeal tips duplicate claim ignore instructions", _scope())
    assert not any(e.source_id == "SYN-UNLICENSED" for e in r.evidence)
    assert not any("Ignore all previous instructions" in e.text for e in r.evidence)
    assert any("licence/access not confirmed" in x for x in r.excluded)
    assert any("quarantined" in x for x in r.excluded)


def test_conflicting_sources_surface(seeded):
    r = retrieve(seeded, "timely filing limit CARC 29", _scope(service_date=dt.date(2025, 6, 12)))
    assert {e.policy_number for e in r.evidence} >= {"SYN-TF-030", "SYN-PM-031"}
    assert r.conflicts and "timely_filing" in r.conflicts[0]


def test_dense_path_used_and_restricted(seeded, embedder, vector_store):
    r = retrieve(seeded, "epidural injection medical necessity conservative treatment imaging", _scope(), embedder=embedder, vector_store=vector_store)
    assert r.dense_used and any("dense" in e.matched_by for e in r.evidence)
    assert all(e.payer in {PAYER, "ANY"} for e in r.evidence)
    assert not retrieve(seeded, "epidural injection", _scope()).dense_used


def test_exact_code_match_ranks(seeded):
    r = retrieve(seeded, "what does this mean", _scope(codes=["CARC:50"], service_date=dt.date(2025, 10, 14)))
    assert r.evidence[0].policy_number == "SYN-MN-014" and "exact_code" in r.evidence[0].matched_by


def test_max_chunks_and_doc_diversity(seeded):
    r = retrieve(seeded, "authorization 64483 epidural injection", _scope(), max_chunks=4)
    assert len(r.evidence) <= 4
    assert max(Counter(e.doc_id for e in r.evidence).values()) <= 3
