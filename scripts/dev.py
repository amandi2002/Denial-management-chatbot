"""One command to run the whole application locally. No PowerShell script policy involved.

  python scripts/dev.py              start backend + frontend, wait until healthy, stop both on Ctrl+C
  python scripts/dev.py --restart    stop whatever is listening on the app ports first, then start
  python scripts/dev.py --stop       stop the backend and frontend
  python scripts/dev.py --status     show what is running and whether the models are installed
  python scripts/dev.py --backend-only

On Windows use start.cmd / stop.cmd in the project root, which call this file with the venv Python.
"""
from __future__ import annotations

import argparse
import shutil
import socket
import subprocess
import sys
import time

from _bootstrap import ROOT

FRONTEND_PORT = 5173


def port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def listeners(port: int) -> list:
    """Processes listening on a TCP port (best effort)."""
    import psutil

    out = []
    try:
        for c in psutil.net_connections(kind="tcp"):
            if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port and c.pid:
                try:
                    out.append(psutil.Process(c.pid))
                except psutil.Error:
                    pass
    except psutil.Error:
        pass
    return out


def stop_tree(proc) -> None:
    import psutil

    try:
        procs = proc.children(recursive=True) + [proc]
    except psutil.Error:
        return
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=5)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass


def _is_ours(proc) -> bool:
    """Only ever stop this project's own servers, never an unrelated program on the same port."""
    try:
        cmd = " ".join(proc.cmdline()).lower()
    except Exception:
        return False
    return ("uvicorn" in cmd and "app.main:app" in cmd) or ("vite" in cmd and str(ROOT).lower() in cmd)


def stop_ports(ports: list[int]) -> int:
    n = 0
    for port in ports:
        for proc in listeners(port):
            if not _is_ours(proc):
                print(f"port {port} is held by pid {proc.pid} ({proc.name()}), which is not this application; left running")
                continue
            target = proc
            try:  # uvicorn and vite run under a launcher parent (python -m ..., cmd /c vite); stop that too
                parent = proc.parent()
                if parent and any(k in " ".join(parent.cmdline()).lower() for k in ("uvicorn", "vite")):
                    target = parent
            except Exception:  # noqa: S110 - parent lookup is best effort
                pass
            print(f"stopping pid {target.pid} ({target.name()}) on port {port}")
            stop_tree(target)
            n += 1
    return n


def status(api_port: int) -> None:
    from app.config import get_settings
    from app.llm.ollama_client import OllamaService, OllamaUnavailable

    s = get_settings()
    for name, port in (("backend", api_port), ("frontend", FRONTEND_PORT)):
        ps = listeners(port)
        print(f"{name:<9} port {port}: " + (", ".join(f"pid {p.pid} ({p.name()})" for p in ps) if ps else "not running"))
    try:
        svc = OllamaService(s)
        svc.installed_models()
        print(f"ollama    {s.ollama_base_url}: reachable, v{svc.version()}")
        for role, m in (("chat", s.ollama_chat_model), ("embedding", s.ollama_embed_model)):
            print(f"  {role:<9} {m}: " + ("installed" if svc.has_model(m) else f"NOT installed -> ollama pull {m}"))
    except OllamaUnavailable as exc:
        print(f"ollama    NOT reachable ({exc}). Start the Ollama app; do not start a second server.")


def wait_healthy(url: str, proc: subprocess.Popen, seconds: int = 90) -> bool:
    import httpx

    t0 = time.time()
    while time.time() - t0 < seconds:
        if proc.poll() is not None:
            return False
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return True
        except Exception:  # noqa: S110 - not up yet; keep polling
            pass
        time.sleep(0.5)
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--restart", action="store_true")
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--backend-only", action="store_true")
    ap.add_argument("--reload", action="store_true", help="uvicorn auto-reload for development")
    args = ap.parse_args()

    from app.config import assert_safe_bind, get_settings

    s = get_settings()
    host, api_port = s.api_host, s.api_port
    probe_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host  # a comparison, not a bind  # noqa: S104  # nosec B104
    ports = [api_port] if args.backend_only else [api_port, FRONTEND_PORT]

    if args.status:
        status(api_port)
        return 0
    if args.stop:
        print("stopped" if stop_ports([api_port, FRONTEND_PORT]) else "nothing of this application was running")
        return 0
    if args.restart:
        stop_ports(ports)
        time.sleep(1.5)

    busy = [p for p in ports if port_open(probe_host, p)]
    if busy:
        print(f"Port(s) {busy} already in use. The app may already be running:")
        status(api_port)
        print(f"\nOpen http://127.0.0.1:{FRONTEND_PORT}  |  restart: start.cmd --restart  |  stop: stop.cmd")
        return 1
    try:
        assert_safe_bind(s)
    except RuntimeError as exc:
        print(f"Refusing to start: {exc}")
        return 2

    status(api_port)
    procs: list[subprocess.Popen] = []
    backend_cmd = [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", str(ROOT / "backend"), "--host", host,
                   "--port", str(api_port), "--no-access-log"]  # the app writes its own access log, without query strings
    if args.reload:
        backend_cmd.append("--reload")
    print("\nstarting backend ...")
    backend = subprocess.Popen(backend_cmd, cwd=ROOT)
    procs.append(backend)
    try:
        if not wait_healthy(f"http://{probe_host}:{api_port}/api/health", backend):
            print("Backend did not become healthy. See the error above.")
            return 3
        print(f"backend ready   http://{probe_host}:{api_port}   (API docs: /docs)")
        if not args.backend_only:
            npm = shutil.which("npm")
            if not npm:
                print("npm not found on PATH. Install Node.js, or use --backend-only.")
                return 4
            if not (ROOT / "frontend" / "node_modules").exists():
                print("installing frontend dependencies (first run) ...")
                subprocess.run([npm, "install", "--no-fund", "--no-audit"], cwd=ROOT / "frontend", check=True)
            print("starting frontend ...")
            frontend = subprocess.Popen([npm, "run", "dev"], cwd=ROOT / "frontend")
            procs.append(frontend)
            if not wait_healthy(f"http://127.0.0.1:{FRONTEND_PORT}/", frontend):
                print("Frontend did not start. See the error above.")
                return 5
            print(f"frontend ready  http://127.0.0.1:{FRONTEND_PORT}")
        print("\nRunning. Press Ctrl+C to stop both.\n")
        while all(p.poll() is None for p in procs):
            time.sleep(1.0)
        print("A process exited; shutting down the other.")
        return 6
    except KeyboardInterrupt:
        print("\nstopping ...")
        return 0
    finally:
        import psutil

        for p in procs:
            if p.poll() is None:
                try:
                    stop_tree(psutil.Process(p.pid))
                except psutil.Error:
                    pass


if __name__ == "__main__":
    raise SystemExit(main())
