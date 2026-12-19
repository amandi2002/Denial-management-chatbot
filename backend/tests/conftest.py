"""Test fixtures. Everything runs offline: in-memory SQLite, in-memory Qdrant, a scripted
fake LLM and a deterministic hashing embedder. No real model or network is used."""
from __future__ import annotations

import hashlib
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

_TMP = Path(tempfile.mkdtemp(prefix="denial_tests_"))
os.environ.update({
    "DATABASE_URL": "sqlite:///:memory:",
    "DATA_ROOT": str(_TMP / "data"),
    "QDRANT_MODE": "memory",
    "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
    "OLLAMA_CHAT_MODEL": "qwen3.5:4b",
    "OLLAMA_EMBED_MODEL": "bge-m3",
    "ALLOW_REAL_PHI": "false",
    "ALLOW_EXTERNAL_LLM": "false",
    "ALLOWED_HOSTS": "127.0.0.1,localhost,testserver",
    "API_TOKEN": "",
    "API_HOST": "127.0.0.1",
    "LOAD_KNOWLEDGE_PACKAGES": "false",  # tests load the PCP/Lab package explicitly (test_pcp_lab.py)
})

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

SAMPLE = ROOT / "data" / "sample"


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TMP, ignore_errors=True)


class FakeChatResult:
    def __init__(self, content: str, model: str = "qwen3.5:4b"):
        self.content = content
        self.model = model
        self.latency_ms = 5
        self.prompt_tokens = 100
        self.output_tokens = 50
        self.tokens_per_second = 10.0


class FakeLLM:
    """Scripted stand-in for OllamaService. `responses` are returned in order."""

    def __init__(self, responses=None, installed=("qwen3.5:4b", "bge-m3:latest"), reachable=True, missing=False):
        self.responses = list(responses or [])
        self.installed = list(installed)
        self.reachable = reachable
        self.missing = missing
        self.calls: list[dict] = []

    def installed_models(self):
        from app.llm.ollama_client import OllamaUnavailable

        if not self.reachable:
            raise OllamaUnavailable("Ollama not reachable at http://127.0.0.1:11434: ConnectError")
        return self.installed

    def version(self):
        return "test"

    def chat_text(self, messages, model=None, on_delta=None, on_wait=None):
        from app.llm.ollama_client import ModelMissing, OllamaUnavailable

        if not self.reachable:
            raise OllamaUnavailable("Ollama not reachable")
        if self.missing:
            raise ModelMissing("Model 'qwen3.5:4b' is not installed in Ollama. Run: ollama pull qwen3.5:4b")
        self.calls.append({"messages": messages})
        content = self.responses.pop(0) if self.responses else "### What this denial means\nNo scripted response. [C1]"
        if callable(content):
            content = content(messages[-1]["content"])
        if on_delta:
            for i in range(0, len(content), 20):
                on_delta(content[i:i + 20])
        return FakeChatResult(content)


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder (dimension 96) for offline dense-path tests."""

    name = "test-hash-embedder"
    dim = 96

    def __init__(self, available=True):
        self._available = available

    def available(self):
        return self._available

    def embed(self, texts):
        from app.ingestion.textutil import tokenize

        out = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in tokenize(t):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


@pytest.fixture()
def db():
    from app.db.models import Base
    from app.db.session import get_sessionmaker, init_engine
    from app.ingestion.registry import sync_registry
    from app.retrieval.lexical import invalidate_lexical_cache

    engine = init_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    invalidate_lexical_cache()
    s = get_sessionmaker()()
    sync_registry(s)
    s.commit()
    yield s
    s.close()
    engine.dispose()


@pytest.fixture()
def vector_store():
    from app.retrieval.vector_store import VectorStore
    from qdrant_client import QdrantClient

    vs = VectorStore(get_settings(), client=QdrantClient(location=":memory:"))
    yield vs
    vs.close()


@pytest.fixture()
def embedder():
    return HashEmbedder()


def seed_kb(db, embedder=None, vector_store=None, policies=None, fixes=True):
    import pandas as pd
    import yaml
    from app.ingestion.code_tables import load_code_records, load_past_fixes
    from app.ingestion.pipeline import ImportMetadata, import_document

    df = pd.read_csv(SAMPLE / "code_records_dev_sample.csv", dtype=str)
    for ctype, sub in df.groupby("code_type"):
        src = {"CARC": "X12-CARC", "RARC": "X12-RARC", "GROUP": "X12-OTHER"}[ctype]
        load_code_records(db, sub.to_csv(index=False).encode(), "s.csv", code_type=ctype, version_label="dev-sample", source_id=src,
                          license_status="unknown", verification_status="unverified_dev_sample")
    if fixes:
        load_past_fixes(db, (SAMPLE / "past_fixes.csv").read_bytes(), "past_fixes.csv", data_origin="synthetic")
    results = {}
    for path in sorted((SAMPLE / "policies").glob("*.md")):
        if policies and path.name not in policies:
            continue
        fm = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
        results[path.name] = import_document(db, path.name, path.read_bytes(), ImportMetadata(source_id=fm["source_id"]),
                                             embedder=embedder, vector_store=vector_store)
    db.commit()
    return results


@pytest.fixture()
def seeded(db, embedder, vector_store):
    seed_kb(db, embedder, vector_store)
    return db


@pytest.fixture()
def runtime_factory(embedder, vector_store):
    from app.services.runtime import Runtime

    def make(llm=None, emb=embedder):
        return Runtime(llm=llm or FakeLLM(), embedder=emb, vector_store=vector_store)

    return make
