import json

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FakeLLM, seed_kb

EXAMPLE = "I have a claim from BCBS TX PPO which was denied for CO 197 how can I fix this"


@pytest.fixture()
def client_factory(db, embedder, vector_store, runtime_factory):
    from app.main import create_app
    from app.services.runtime import set_runtime

    seed_kb(db, embedder, vector_store)
    clients = []

    def make(llm=None):
        set_runtime(runtime_factory(llm or FakeLLM()))
        c = TestClient(create_app())
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)
    set_runtime(None)


def test_health_reports_models_and_past_fixes(client_factory):
    h = client_factory().get("/api/health").json()
    comps = {c["name"]: c for c in h["components"]}
    assert comps["chat_model"]["status"] == "ok" and comps["past_fixes"]["data"]["synthetic"] == 33
    down = client_factory(FakeLLM(reachable=False)).get("/api/health").json()
    assert {c["name"]: c for c in down["components"]}["ollama"]["status"] == "unavailable"


def test_chat_creates_conversation_and_history(client_factory):
    c = client_factory()
    r = c.post("/api/chat", json={"message": EXAMPLE}).json()
    cid = r["conversation_id"]
    assert r["title"] == "Blue Cross Blue Shield of Texas · PPO · CO-197"
    assert r["message"]["role"] == "assistant" and r["message"]["details"]["fixes"]
    c.post("/api/chat", json={"message": "what documents do I need?", "conversation_id": cid})
    conv = c.get(f"/api/conversations/{cid}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    assert conv["context"]["carc"] == "197"
    listed = c.get("/api/conversations").json()
    assert listed[0]["id"] == cid and listed[0]["messages"] == 4
    assert c.patch(f"/api/conversations/{cid}", json={"title": "Renamed"}).json()["title"] == "Renamed"
    assert c.delete(f"/api/conversations/{cid}").status_code == 204
    assert c.get(f"/api/conversations/{cid}").status_code == 404


def test_chat_rejects_identifiers_and_unknown_conversation(client_factory):
    c = client_factory()
    r = c.post("/api/chat", json={"message": "SSN 123-45-6789 denied CO 197"})
    assert r.status_code == 422 and "123-45-6789" not in r.text
    assert c.post("/api/chat", json={"message": "hi", "conversation_id": 999}).status_code == 404
    assert c.post("/api/chat", json={"message": "   "}).status_code == 422


def test_stream_emits_context_deltas_then_done(client_factory):
    c = client_factory(FakeLLM(["### How to fix it\n1. Check the portal for the authorization [F1]. Bogus [P42]."]))
    with c.stream("POST", "/api/chat/stream", json={"message": EXAMPLE}) as r:
        body = "".join(r.iter_text())
    events = [(blk.split("\n")[0][7:], json.loads(blk.split("\n")[1][6:])) for blk in body.strip().split("\n\n")]
    kinds = [k for k, _ in events]
    assert kinds[0] == "conversation" and "context" in kinds and "delta" in kinds and kinds[-1] == "done"
    final = events[-1][1]["message"]
    assert "[P42]" not in final["content"] and any("P42" in w for w in final["details"]["warnings"])


def test_fixes_list_add_import_delete(client_factory):
    c = client_factory()
    assert len(c.get("/api/fixes", params={"carc": "197", "payer": "BCBS TX"}).json()) == 6
    new = c.post("/api/fixes", json={"payer": "bcbstx", "plan_type": "PPO", "carc": "197", "group_code": "co",
                                     "root_cause": "Auth was for a different facility.", "fix_applied": "Auth updated; corrected claim.",
                                     "outcome": "paid"}).json()
    assert new["payer"] == "Blue Cross Blue Shield of Texas" and new["group_code"] == "CO" and new["data_origin"] == "internal"
    assert c.post("/api/fixes", json={"payer": "x", "carc": "1", "root_cause": "SSN 123-45-6789", "fix_applied": "abc",
                                      "outcome": "paid"}).status_code == 422
    csv = b"payer,carc,root_cause,fix_applied,outcome\nAetna,16,Missing NPI on claim,Added NPI and resubmitted,paid\n"
    assert c.post("/api/fixes/import", files={"file": ("f.csv", csv, "text/csv")}).json() == {"imported": 1}
    bad = b"payer,carc,root_cause,fix_applied,outcome\nAetna,16,x,y,won\n"
    assert c.post("/api/fixes/import", files={"file": ("f.csv", bad, "text/csv")}).status_code == 422
    assert c.delete(f"/api/fixes/{new['id']}").status_code == 204


def test_sources_and_evidence(client_factory):
    c = client_factory()
    rows = {r["source_id"]: r for r in c.get("/api/sources").json()}
    assert rows["SYN-DEMO"]["state"] == "READY" and rows["INTERNAL-SOP"]["documents"] == 2
    docs = c.get("/api/sources/SYN-DEMO/documents").json()
    assert docs
    chat = c.post("/api/chat", json={"message": EXAMPLE}).json()
    chunk_id = chat["message"]["details"]["sources"][0]["chunk_id"]
    assert c.get(f"/api/evidence/{chunk_id}").json()["version"]["source_id"] == "INTERNAL-SOP"
