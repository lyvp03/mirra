"""Start the whole shop on this computer with one command, for trying it out and for a demo.

    python scripts/dev_up.py                   # http://localhost:3000; Ctrl+C stops what it started
    python scripts/dev_up.py --webcam ikawn    # this time with the other webcam provider

Docker Desktop must be running. Starts compose's Postgres, Redis and MinIO, then core_api (:8000)
and its worker, ai_service (:8001) and its worker, and the web (:3000). The addresses and database
passwords are docker-compose.yml's dev defaults; provider keys stay in the .env files, which this
script does not read.
Logs: .dev-run/*.log. Docker's containers are left running, so the data stays.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / ".dev-run"
KEYS = ROOT / ".dev-keys" / "service-keys.txt"
CORE, AI, WEB = "http://127.0.0.1:8000", "http://127.0.0.1:8001", "http://localhost:3000"
JWKS = f"{CORE}/api/v1/.well-known/jwks.json"
READY_SECONDS = 120


def service_keys() -> tuple[str, str]:
    """The keys core and ai_service show each other; made once for this computer."""
    if not KEYS.exists():
        KEYS.parent.mkdir(exist_ok=True)
        KEYS.write_text(f"{secrets.token_hex(24)}\n{secrets.token_hex(24)}\n", encoding="utf-8")
    to_core, to_ai = KEYS.read_text(encoding="utf-8").split()
    return to_core, to_ai


def commands(webcam: str | None) -> dict[str, tuple[Path, dict[str, str], list[str]]]:
    to_core, to_ai = service_keys()
    shared = {
        "ENV": "dev",
        "REDIS_URL": "redis://127.0.0.1:6379/0",
        "MINIO_ENDPOINT": "127.0.0.1:9000",
        "MINIO_ACCESS_KEY": "mirra_minio",
        "MINIO_SECRET_KEY": "mirra_minio_dev",
        "MINIO_SECURE": "false",
        "WEB_ORIGIN": WEB,
        "PYTHONUTF8": "1",
    }
    core = shared | {
        "DATABASE_URL": "postgresql+asyncpg://mirra_core:mirra_core_dev@127.0.0.1:5432/mirra",
        "PUBLIC_WEB_URL": WEB,
        "JWT_PRIVATE_KEY_PATH": "../.dev-keys/private.pem",
        "INTERNAL_SERVICE_KEY": to_core,
        "AI_SERVICE_URL": AI,
        "AI_SERVICE_KEY": to_ai,
    }
    ai = shared | {
        "DATABASE_URL": "postgresql+asyncpg://mirra_ai:mirra_ai_dev@127.0.0.1:5432/mirra",
        "JWKS_URL": JWKS,
        "CORE_API_BASE_URL": CORE,
        "CORE_SERVICE_KEY": to_core,
        "INTERNAL_SERVICE_KEY": to_ai,
        "TRYON_POLL_SECONDS": "5",
    }
    if webcam:
        ai["REALTIME_PROVIDER"] = webcam
    run = ["uv", "run", "python", "-m"]
    serve = ["uv", "run", "uvicorn", "core_api.main:create_app", "--factory", "--port", "8000"]
    return {
        "core": (ROOT / "core_api", core, serve),
        "core-worker": (ROOT / "core_api", core, [*run, "core_api.workers", "run"]),
        "ai": (ROOT / "ai_service", ai, [*run, "ai_service.eval.dev_app"]),
        "ai-worker": (ROOT / "ai_service", ai, [*run, "ai_service.eval.dev_worker", "run"]),
        "web": (ROOT / "web", {}, ["pnpm", "dev"]),
    }


def listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def answers(url: str) -> bool:
    """Any HTTP answer below 500 counts: the service is up."""
    try:
        with urllib.request.urlopen(url, timeout=30):
            return True
    except urllib.error.HTTPError as error:
        return error.code < 500
    except OSError:
        return False


def wait_for(name: str, ready, process: subprocess.Popen | None = None) -> bool:
    end = time.monotonic() + READY_SECONDS
    while time.monotonic() < end:
        if process is not None and process.poll() is not None:
            break
        if ready():
            print(f"  {name}: ready", flush=True)
            return True
        time.sleep(1)
    print(f"  {name}: NOT READY, see {LOGS / name}.log", flush=True)
    return False


def stop(processes: dict[str, subprocess.Popen]) -> None:
    for process in processes.values():
        if process.poll() is None:
            if os.name == "nt":  # uv and pnpm start children, which terminate() would leave behind
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, check=False)
            else:
                process.terminate()


def start(webcam: str | None, processes: dict[str, subprocess.Popen]) -> bool:
    """Start every service into `processes`; True once they all answer."""
    if not wait_for("postgres", lambda: listening(5432)):
        return False
    for name, (folder, env, command) in commands(webcam).items():
        program = shutil.which(command[0])
        if program is None:
            print(f"{command[0]} is not installed.")
            return False
        with (LOGS / f"{name}.log").open("w", encoding="utf-8") as log:
            processes[name] = subprocess.Popen(
                [program, *command[1:]], cwd=folder, env=os.environ | env,
                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    return all([
        wait_for("core", lambda: answers(JWKS), processes["core"]),
        wait_for("ai", lambda: answers(f"{AI}/ai/v1/health"), processes["ai"]),
        wait_for("web", lambda: answers(WEB), processes["web"]),
    ])


def watch(processes: dict[str, subprocess.Popen]) -> None:
    """Until Ctrl+C: say it when a service stops by itself."""
    told: set[str] = set()
    while True:
        for name, process in processes.items():
            if process.poll() is not None and name not in told:
                told.add(name)
                print(f"{name} STOPPED, see {LOGS / name}.log", flush=True)
        time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--webcam", choices=["selfhost", "ikawn"], help="default: ai_service/.env")
    args = parser.parse_args()
    busy = [port for port in (3000, 8000, 8001) if listening(port)]
    if busy:
        print(f"Already in use: ports {busy}. Is the shop running in another window?")
        return 1
    up = ["docker", "compose", "up", "-d", "--no-recreate"]
    if subprocess.run(up, cwd=ROOT, check=False).returncode != 0:
        print("Docker did not start. Open Docker Desktop, wait until it runs, then try again.")
        return 1
    LOGS.mkdir(exist_ok=True)
    processes: dict[str, subprocess.Popen] = {}
    try:
        if not start(args.webcam, processes):
            return 1
        print(f"\nOpen {WEB}  (admin: {WEB}/admin)", flush=True)
        print("Leave this window open; Ctrl+C stops the shop.", flush=True)
        watch(processes)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        stop(processes)
        print("Stopped. Docker keeps running with the data.", flush=True)


if __name__ == "__main__":
    sys.exit(main())
