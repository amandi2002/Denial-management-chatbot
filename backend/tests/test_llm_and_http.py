"""Streaming model client and HTTP boundary controls."""
import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient


# ------------------------------------------------------------------ streaming model client
class _Chunk:
    def __init__(self, content="", **stats):
        self.message = type("M", (), {"content": content})()
        for k, v in stats.items():
            setattr(self, k, v)


def _service(chunks, **settings_kw):
    from app.config import Settings
    from app.llm.ollama_client import OllamaService

    svc = OllamaService(Settings(**settings_kw))
    seen = {}

    class Client:
        def chat(self, **kw):
            seen.update(kw)
            return iter(chunks)

    svc._client = Client()
    svc.require = lambda name: None
    return svc, seen


def test_chat_text_streams_pieces_and_reports_speed():
    pieces = ["### What", " this denial", " means\n", "Auth absent [C2]."]
    chunks = [_Chunk(p) for p in pieces] + [_Chunk("", prompt_eval_count=100, eval_count=24, eval_duration=4_000_000_000)]
    svc, seen = _service(chunks)
    got = []
    res = svc.chat_text([{"role": "user", "content": "q"}], on_delta=got.append)
    assert got == pieces and res.content == "".join(pieces)
    assert res.prompt_tokens == 100 and res.output_tokens == 24 and res.tokens_per_second == 6.0
    assert seen["stream"] is True and seen["think"] is False and "format" not in seen and seen["options"]["seed"] == 7


def test_chat_json_still_constrains_output():
    svc, seen = _service([_Chunk('{"ok": true}')])
    assert svc.chat_json("s", "u", {"type": "object"}).content == '{"ok": true}'
    assert seen["format"] == {"type": "object"}


def test_total_timeout_releases_the_generation_slot():
    import time

    def slow():
        for _ in range(50):
            time.sleep(0.02)
            yield _Chunk("x")

    svc, _ = _service(slow(), ollama_timeout_seconds=0.05)
    with pytest.raises(TimeoutError):
        svc.chat_text([{"role": "user", "content": "u"}])
    svc2, _ = _service([_Chunk("ok", eval_count=1, eval_duration=1_000_000)])
    assert svc2.chat_text([{"role": "user", "content": "u"}]).content == "ok"


def test_second_request_queues_then_gives_up_cleanly():
    from app.config import get_app_config
    from app.llm import ollama_client as oc

    svc, _ = _service([_Chunk("x")])
    waited = []
    cfg = get_app_config().setdefault("llm", {})
    old = cfg.get("queue_wait_seconds")
    cfg["queue_wait_seconds"] = 0.05
    assert oc._GENERATION_SLOT.acquire(blocking=False)
    try:
        with pytest.raises(oc.LLMBusy):
            svc.chat_text([{"role": "user", "content": "u"}], on_wait=lambda: waited.append(1))
    finally:
        oc._GENERATION_SLOT.release()
        cfg["queue_wait_seconds"] = old
    assert waited == [1]


# ------------------------------------------------------------------ HTTP boundary
def _guarded(**kw):
    from app.security.http import ApiGuardMiddleware

    async def ok(_):
        return JSONResponse({"ok": True})

    app = Starlette(routes=[Route("/api/health", ok), Route("/api/fixes", ok, methods=["GET", "POST"]), Route("/api/chat", ok, methods=["POST"])])
    params = dict(allowed_hosts=["127.0.0.1", "localhost", "testserver"], allowed_origins=["http://127.0.0.1:5173"])
    params.update(kw)
    return TestClient(ApiGuardMiddleware(app, **params))


def test_host_allowlist_blocks_dns_rebinding():
    c = _guarded()
    assert c.get("/api/fixes").status_code == 200
    assert c.get("/api/fixes", headers={"Host": "attacker.example"}).status_code == 400


def test_cross_site_writes_are_refused():
    c = _guarded()
    assert c.post("/api/fixes", headers={"Origin": "http://127.0.0.1:5173"}).status_code == 200
    assert c.post("/api/fixes").status_code == 200  # CLI / scripts send no Origin
    assert c.post("/api/fixes", headers={"Origin": "https://attacker.example"}).status_code == 403
    assert c.post("/api/fixes", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/api/fixes", headers={"Content-Length": str(10**10)}, content=b"").status_code == 413


def test_security_headers_and_token():
    r = _guarded().get("/api/fixes")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store" and len(r.headers["x-request-id"]) == 16
    c = _guarded(api_token="s3cret-token")
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/fixes").status_code == 401
    assert c.get("/api/fixes", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200


def test_chat_rate_limit():
    c = _guarded(chat_per_minute=2)
    assert [c.post("/api/chat").status_code for _ in range(3)] == [200, 200, 429]
    assert c.post("/api/fixes").status_code == 200  # separate bucket


def test_non_loopback_bind_requires_a_token():
    from app.config import Settings, assert_safe_bind

    assert_safe_bind(Settings(api_host="127.0.0.1", api_token=""))
    with pytest.raises(RuntimeError):
        assert_safe_bind(Settings(api_host="0.0.0.0", api_token=""))
