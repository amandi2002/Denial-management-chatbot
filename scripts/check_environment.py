"""Phase 0 environment report: Python, packages, hardware, Node, Ollama, models, stores.

  python scripts/check_environment.py              # print report
  python scripts/check_environment.py --write      # also write docs/environment_report.md
  python scripts/check_environment.py --smoke      # also run one synthetic chat + one embedding (only if models installed)
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata as md
import platform
import shutil
import subprocess
import sys
import time

from _bootstrap import ROOT

PACKAGES = ["fastapi", "uvicorn", "pydantic", "pydantic-settings", "sqlalchemy", "qdrant-client", "rank-bm25", "ollama",
            "numpy", "pandas", "scipy", "scikit-learn", "torch", "transformers", "sentence-transformers", "pymupdf", "docling",
            "openpyxl", "python-docx", "beautifulsoup4", "lxml", "requests", "httpx", "python-dotenv", "pytest", "python-multipart"]


def _cmd(args: list[str]) -> str:
    exe = shutil.which(args[0])
    if not exe:
        return "not found"
    try:
        return subprocess.run([exe, *args[1:]], capture_output=True, text=True, timeout=15).stdout.strip() or "?"
    except Exception as exc:
        return f"error: {type(exc).__name__}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    lines: list[str] = ["# Environment report", "", f"Generated {dt.datetime.now().isoformat(timespec='seconds')} by scripts/check_environment.py", ""]

    def add(k: str, v: object) -> None:
        lines.append(f"- **{k}:** {v}")
        print(f"{k}: {v}")

    add("OS", f"{platform.system()} {platform.release()} ({platform.machine()})")
    add("Python", f"{sys.version.split()[0]} at {sys.executable}")
    add("In virtual environment", sys.prefix != sys.base_prefix)
    try:
        import psutil

        vm = psutil.virtual_memory()
        add("RAM", f"{vm.total / 2**30:.1f} GiB total, {vm.available / 2**30:.1f} GiB available")
        add("CPU", f"{psutil.cpu_count(logical=False)} cores / {psutil.cpu_count()} threads")
    except ImportError:
        add("RAM", "psutil not installed")
    du = shutil.disk_usage(ROOT)
    add("Free disk (project drive)", f"{du.free / 2**30:.1f} GiB")
    try:
        import torch

        add("CUDA GPU", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none detected (CPU inference)")
    except Exception:
        add("CUDA GPU", "torch unavailable")
    add("Node.js", _cmd(["node", "--version"]))
    add("npm", _cmd(["npm", "--version"]))

    lines += ["", "## Python packages", ""]
    for p in PACKAGES:
        try:
            v = md.version(p)
        except md.PackageNotFoundError:
            v = "MISSING"
        lines.append(f"- {p}: {v}")
    print("packages:", ", ".join(f"{p}={md.version(p) if _has(p) else 'MISSING'}" for p in PACKAGES))

    from app.config import get_settings
    from app.llm.ollama_client import OllamaService, OllamaUnavailable

    s = get_settings()
    lines += ["", "## Ollama", ""]
    svc = OllamaService(s)
    try:
        installed = svc.installed_models()
        add("Ollama", f"reachable at {s.ollama_base_url} (version {svc.version()})")
        add("Installed models", ", ".join(installed) or "none")
        for role, name in (("Chat model", s.ollama_chat_model), ("Embedding model", s.ollama_embed_model)):
            ok = svc.has_model(name)
            add(role, f"{name}: {'installed' if ok else 'NOT installed -> run: ollama pull ' + name}")
        if args.smoke:
            if svc.has_model(s.ollama_chat_model):
                t0 = time.perf_counter()
                res = svc.chat_json("Reply in JSON.", "Synthetic test: return {\"ok\": true}.", {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]})
                add("Chat smoke test", f"{res.content[:80]!r} in {time.perf_counter() - t0:.1f}s (prompt {res.prompt_tokens} / output {res.output_tokens} tokens)")
            else:
                add("Chat smoke test", "skipped (model not installed)")
            if svc.has_model(s.ollama_embed_model):
                vec = svc.embed(["synthetic embedding test"])[0]
                add("Embedding smoke test", f"dimension {len(vec)} (vector collection is created with this size)")
            else:
                add("Embedding smoke test", "skipped (model not installed)")
    except OllamaUnavailable as exc:
        add("Ollama", f"NOT reachable: {exc}. Start the Ollama application; do not start a second server.")

    lines += ["", "## Configuration", ""]
    for k in ("ollama_chat_model", "ollama_embed_model", "ollama_num_ctx", "qdrant_mode", "database_url", "allow_real_phi", "allow_external_llm"):
        add(k, getattr(s, k))
    if args.write:
        out = ROOT / "docs" / "environment_report.md"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote {out}")


def _has(p: str) -> bool:
    try:
        md.version(p)
        return True
    except md.PackageNotFoundError:
        return False


if __name__ == "__main__":
    main()
