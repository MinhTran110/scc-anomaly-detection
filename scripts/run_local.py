"""Cross-platform (Windows & Linux) local launcher for FastAPI + React UI.

Usage:
    python scripts/run_local.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def main() -> int:
    npm_bin = shutil.which("npm")
    if not npm_bin:
        print("Error: npm not found on PATH. Install Node.js 20+ to run the React frontend.")
        return 1

    if not (FRONTEND / "node_modules").exists():
        print("[setup] Installing frontend dependencies via npm install...")
        subprocess.run([npm_bin, "install"], cwd=str(FRONTEND), check=True)

    env = os.environ.copy()
    env.setdefault("PYTHONPATH", str(ROOT))

    api_cmd = [
        sys.executable, "-m", "uvicorn",
        "api.fastapi_app:app",
        "--host", "127.0.0.1",
        "--port", "8001",
    ]
    ui_cmd = [npm_bin, "run", "dev"]

    print("[start] FastAPI backend  -> http://127.0.0.1:8001 (Swagger: /docs)")
    print("[start] React + Vite UI  -> http://localhost:5173")
    api_proc = subprocess.Popen(api_cmd, cwd=str(ROOT), env=env)
    ui_proc = subprocess.Popen(ui_cmd, cwd=str(FRONTEND), env=env)
    try:
        api_proc.wait()
    except KeyboardInterrupt:
        print("\n[stop] Shutting down local servers...")
    finally:
        for proc in (ui_proc, api_proc):
            if proc.poll() is None:
                proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
