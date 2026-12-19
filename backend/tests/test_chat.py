import datetime as dt

import pytest
from app.db.models import Conversation, Message
from app.services.chat import SYSTEM_PROMPT, answer_turn, conversation_title, validate_answer
from app.services.fixes import find_fixes
from app.services.query_parser import QueryContext, canonical_payer, parse_query

from tests.conftest import FakeLLM

EXAMPLE = "I have a claim from BCBS TX PPO which was denied for CO 197 how can I fix this"


# ------------------------------------------------------------------ question parsing
def test_parses_the_example_question():
    c = parse_query(EXAMPLE)
    assert (c.payer, c.plan_type, c.state, c.group_code, c.carc) == ("Blue Cross Blue Shield of Texas", "PPO", "TX", "CO", "197")
    assert c.rarcs == [] and c.service_date is None and c.code_label == "CO-197"


@pytest.mark.parametrize("text,expected", [
    ("UHC denied CO-16 with N290 and M51", {"payer": "UnitedHealthcare", "carc": "16", "rarcs": ["N290", "M51"]}),
    ("Humana Medicare Advantage CO 50", {"payer": "Humana", "plan_type": "Medicare Advantage", "carc": "50"}),
    ("Medicare Advantage HMO denial PR-204", {"payer": None, "plan_type": "Medicare Advantage HMO", "group_code": "PR", "carc": "204"}),
    ("Original Medicare CO-97 M80 for 20610", {"payer": "Medicare", "carc": "97", "rarcs": ["M80"], "procedure_codes": ["20610"]}),
    ("denial code 29 from aetna, DOS 03/15/2026", {"payer": "Aetna", "carc": "29", "service_date": dt.date(2026, 3, 15)}),
    ("Cigna POS 11 claim billed $12500.00 denied CO 4", {"payer": "Cigna", "plan_type": None, "carc": "4", "procedure_codes": []}),
    ("need PA? member ID missing, MD says CO 197", {"state": None, "carc": "197"}),
])
def test_parse_variants(text, expected):
    c = parse_query(text)
    for k, v in expected.items():
        assert getattr(c, k) == v, (k, getattr(c, k))


def test_follow_up_keeps_context_and_new_code_replaces_old():
    first = parse_query(EXAMPLE)
    follow = parse_query("what documents do I need for the reconsideration?").merged_onto(first)
    assert (follow.payer, follow.plan_type, follow.carc) == (first.payer, "PPO", "197")
    switched = parse_query("and what about CO 16 N290?").merged_onto(follow)
    assert (switched.carc, switched.rarcs, switched.payer) == ("16", ["N290"], first.payer)
    other = parse_query("same denial but Aetna").merged_onto(switched)
    assert other.payer == "Aetna" and other.plan_type is None and other.carc == "16"
    assert QueryContext.from_dict(other.to_dict()) == other


def test_canonical_payer():
    assert canonical_payer("bcbstx") == "Blue Cross Blue Shield of Texas"
    assert canonical_payer("United Healthcare") == "UnitedHealthcare"
    assert canonical_payer("Some Local Plan") is None


# ------------------------------------------------------------------ past fixes
def test_fixes_for_example_rank_same_payer_and_successful_first(seeded):
    fixes = find_fixes(seeded, parse_query(EXAMPLE), EXAMPLE)
    assert len(fixes) == 3 and [m.ref for m in fixes] == ["F1", "F2", "F3"]
    assert all(m.fix.carc == "197" and m.fix.payer == "Blue Cross Blue Shield of Texas" for m in fixes)
    assert fixes[0].fix.outcome == "paid" and "same payer" in fixes[0].match_reasons
    assert all(m.fix.data_origin == "synthetic" for m in fixes)


def test_fixes_never_cross_carc_and_fall_back_to_other_payers(seeded):
    ctx = parse_query("Cigna denied CO 197")
    fixes = find_fixes(seeded, ctx, "Cigna denied CO 197")
    assert fixes and all(m.fix.carc == "197" for m in fixes) and not any(m.same_payer for m in fixes)
    assert find_fixes(seeded, parse_query("CO 999"), "CO 999") == []


# ------------------------------------------------------------------ answer checks
def test_validator_removes_unknown_citations_and_flags_unsourced_numbers():
    text = ("<think>hidden</think>Send a corrected claim [P1, P9]. Appeal within 90 days [F7]. "
            "Call 800-555-0100 or see https://example.com/x. Limit is 180 days [P1].")
    out, warnings = validate_answer(text, {"P1", "F1", "C1"}, "passage says 180 days")
    assert "<think>" not in out and "[P1]" in out and "P9" not in out and "[F7]" not in out
    assert any("P9" in w and "F7" in w for w in warnings)
    assert any("'90 days'" in w for w in warnings) and not any("'180 days'" in w for w in warnings)
    assert any("phone/fax" in w for w in warnings) and any("link" in w for w in warnings)


def _conv(db, text=EXAMPLE):
    conv = Conversation(title="New chat", context={})
    db.add(conv)
    db.flush()
    db.add(Message(conversation_id=conv.id, role="user", content=text))
    db.flush()
    db.refresh(conv)
    return conv


def test_example_turn_uses_codes_sop_and_fixes_and_says_payer_policy_missing(seeded, runtime_factory):
    llm = FakeLLM(["### What this denial means\nAuthorization was absent [C2].\n### How to fix it\n1. Check the portal [P1].\n"
                   "### From past fixes\nThe auth number was missing [F1]."])
    events = []
    ans = answer_turn(seeded, _conv(seeded), EXAMPLE, runtime=runtime_factory(llm), emit=lambda k, p: events.append(k))
    d = ans.details
    assert d["generation_mode"] == "llm" and ans.model == "qwen3.5:4b" and not d["warnings"]
    assert [c["code"] for c in d["codes"]] == ["CO", "197"]
    assert d["sources"] and all(s["payer"] == "ANY" for s in d["sources"])  # no BCBS TX document exists
    assert any(s["doc_role"] == "internal_sop" for s in d["sources"])
    assert [f["fix_ref"] for f in d["fixes"]][:1] == ["SYN-FIX-001"]
    assert any("No Blue Cross Blue Shield of Texas PPO policy is in the knowledge base" in n for n in d["notices"])
    assert {"status", "context", "delta"} <= set(events)
    prompt = llm.calls[0]["messages"][-1]["content"]
    assert llm.calls[0]["messages"][0]["content"] == SYSTEM_PROMPT
    assert "[F1] SYN-FIX-001, SYNTHETIC example (fictional). Payer: Blue Cross Blue Shield of Texas. Plan: PPO. Denial: CO-197 N54." in prompt
    assert "[C2] CARC 197" in prompt
    assert "Do not describe payer-specific rules" not in prompt  # SOP passages were found


def test_past_fix_from_another_plan_is_labelled_as_such(seeded, runtime_factory):
    q = "BCBS TX HMO claim denied CO 197"
    llm = FakeLLM()
    answer_turn(seeded, _conv(seeded, q), q, runtime=runtime_factory(llm))
    prompt = llm.calls[0]["messages"][-1]["content"]
    assert "Plan: HMO. Denial: CO-197." in prompt
    assert "Plan: PPO. Denial: CO-197 N54 (different plan type: this fix was PPO, the claim is HMO)." in prompt


def test_payer_policy_used_when_indexed(seeded, runtime_factory):
    q = "Lone Star Synthetic Health PPO denied CO 197 N54 for 64483, DOS 02/04/2026"
    ans = answer_turn(seeded, _conv(seeded, q), q, runtime=runtime_factory(FakeLLM()))
    assert any(s["policy_number"] == "SYN-AUTH-001" for s in ans.details["sources"])
    assert not any("knowledge base" in n for n in ans.details["notices"])


def test_model_unavailable_falls_back_to_listing_what_was_found(seeded, runtime_factory):
    ans = answer_turn(seeded, _conv(seeded), EXAMPLE, runtime=runtime_factory(FakeLLM(missing=True)))
    assert ans.details["generation_mode"] == "fallback" and ans.model is None
    assert "local model was not used" in ans.content and "[F1]" in ans.content and "CARC 197" in ans.content


def test_follow_up_turn_sends_short_history_and_reuses_context(seeded, runtime_factory):
    conv = _conv(seeded)
    seeded.add(Message(conversation_id=conv.id, role="assistant", content="First answer. " * 100))
    seeded.add(Message(conversation_id=conv.id, role="user", content="what documents do I need?"))
    conv.context = parse_query(EXAMPLE).to_dict()
    seeded.flush()
    seeded.refresh(conv)
    llm = FakeLLM()
    ans = answer_turn(seeded, conv, "what documents do I need?", runtime=runtime_factory(llm))
    roles = [m["role"] for m in llm.calls[0]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert len(llm.calls[0]["messages"][2]["content"]) < 700
    assert ans.context.carc == "197" and ans.context.payer == "Blue Cross Blue Shield of Texas"


def test_conversation_title():
    assert conversation_title(parse_query(EXAMPLE), EXAMPLE) == "Blue Cross Blue Shield of Texas · PPO · CO-197"
    assert conversation_title(QueryContext(), "how do appeals work in general?") == "how do appeals work in general?"
