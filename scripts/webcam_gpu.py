"""Keep the webcam try-on's GPU warm for a few minutes, at a capped cost (ADR 0040, option D).

    python scripts/webcam_gpu.py on --minutes 10    # deploy, start, say when ready, then stop
    python scripts/webcam_gpu.py off                # stop the GPU now
    python scripts/webcam_gpu.py status             # deployed? GPU running? starts nothing

`on` stops the GPU when the minutes are over, on Ctrl+C and on any error. Should this computer
sleep or lose its network, the pings stop and Modal turns the GPU off 60 s later by itself
(`scaledown_window`). Needs a signed-in Modal CLI (`uvx modal`) and curl; no key: `/health` is
enough to start the container.

Stopping the GPU stops the app's containers and leaves the app deployed: the shop warms the GPU
and opens its sessions on that deployment (option C). `modal app stop mirra-wearact-live`
undeploys it instead, and every webcam session then fails with REALTIME_PROVIDER_ERROR until the
next deploy (as from 2026-12-20 to 2026-12-25); it is only for an emergency.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

APP = "mirra-wearact-live"
APP_FILE = Path(__file__).resolve().parent.parent / "tryon_gpu" / "modal_app.py"
USD_PER_SECOND = 0.0012  # H100, 4 CPU, 32 GB: the price in ai_service's config
MAX_MINUTES = 90  # a defence that runs late; about 6.50 USD
MAX_START_SECONDS = 300  # a start slower than this is given up, and the GPU stopped
PING_SECONDS = 20  # under the container's 60 s of idling
# How often stop() looks again, 3 s apart: a graceful stop lets a running session (at most 60 s)
# finish, and a container nobody stopped idles out after 60 s.
STOP_POLLS = 40


def modal(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ | {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "COLUMNS": "200"}
    return subprocess.run(
        ["uvx", "modal", *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )


def usd(seconds: float) -> str:
    return f"{seconds * USD_PER_SECOND:.2f} USD"


def healthy(url: str, timeout: float) -> bool:
    """One GET /health: starts a cold container and waits for it (-L: Modal's 303 at 150 s)."""
    answer = subprocess.run(
        ["curl", "-sL", "--max-time", str(int(timeout)), f"{url}/health"],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return bool(json.loads(answer.stdout)["loaded"])
    except (ValueError, KeyError, TypeError):
        return False


def containers() -> list[str] | None:
    """The ids of the app's running containers; None when Modal could not be asked."""
    listed = modal("container", "list", "--json")
    if listed.returncode != 0:
        return None
    try:
        rows = json.loads(listed.stdout)
        return [row["container_id"] for row in rows if row["app_name"] == APP]
    except (ValueError, KeyError, TypeError):
        return None


def deployed() -> bool | None:
    """Whether the shop can reach the app; None when Modal could not be asked."""
    listed = modal("app", "list", "--json")
    if listed.returncode != 0:
        return None
    try:
        rows = json.loads(listed.stdout)
        return any(row["description"] == APP and row["state"] == "deployed" for row in rows)
    except (ValueError, KeyError, TypeError):
        return None


def stop() -> bool:
    """Turn the GPU off and keep the app deployed; True once Modal lists no container of it.

    Never `modal app stop` (see the top of this file). `--graceful` lets a request in flight
    finish: a cancelled one is rescheduled, and that would start the GPU again."""
    for container in containers() or ():
        modal("container", "stop", "--graceful", "--yes", container)
    for _ in range(STOP_POLLS):
        if containers() == []:
            return True
        time.sleep(3)
    return False


def status() -> int:
    """What runs, asked of Modal; starts nothing."""
    is_deployed, running = deployed(), containers()
    if is_deployed is None or running is None:
        print("Could not ask Modal: is `uvx modal` signed in?")
        return 1
    if not is_deployed:
        print(f"{APP} is NOT DEPLOYED: every webcam session fails until `on` deploys it again.")
        return 1
    print("Deployed, GPU running" if running else "Deployed, GPU off")
    return 0


def on(minutes: int) -> int:
    ceiling = MAX_START_SECONDS + minutes * 60 + 60
    print(f"At most {usd(ceiling)}: the start, {minutes} min ready, the stop.", flush=True)
    started = None
    try:
        deploy = modal("deploy", str(APP_FILE))
        url = re.search(r"https://\S+\.modal\.run", deploy.stdout)
        if deploy.returncode != 0 or url is None:
            print("Deploy failed:\n" + (deploy.stdout + deploy.stderr)[-800:])
            return 1
        print(f"Deployed: {url[0]}\nStarting the GPU...", flush=True)
        started = time.monotonic()
        while not healthy(url[0], MAX_START_SECONDS - (time.monotonic() - started)):
            if time.monotonic() - started > MAX_START_SECONDS - 5:
                print("The GPU did not get ready in time.")
                return 1
            time.sleep(3)
        ready = time.monotonic()
        print(f"READY after {ready - started:.0f} s; stops by itself in {minutes} min.", flush=True)
        while (left := minutes * 60 - (time.monotonic() - ready)) > 0:
            time.sleep(min(PING_SECONDS, left))
            # Asked of the GPU each time, not assumed: the line says what it answered just now.
            state = "READY" if healthy(url[0], 10) else "NOT ANSWERING"
            left = max(0.0, minutes * 60 - (time.monotonic() - ready))
            print(
                f"{time.strftime('%H:%M:%S')} {state}, {left / 60:.0f} min left, "
                f"about {usd(time.monotonic() - started)} so far",
                flush=True,
            )
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        gone = stop()
        spent = usd(time.monotonic() - started) if started is not None else usd(0)
        print(
            f"GPU off, about {spent}."
            if gone
            else "STOP NOT CONFIRMED: check https://modal.com/apps now.",
            flush=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("on").add_argument(
        "--minutes",
        type=int,
        default=10,
        choices=range(1, MAX_MINUTES + 1),
        metavar=f"1..{MAX_MINUTES}",
    )
    commands.add_parser("off")
    commands.add_parser("status")
    args = parser.parse_args()
    if args.command == "on":
        return on(args.minutes)
    if args.command == "off":
        gone = stop()
        print(
            "GPU off, app still deployed."
            if gone
            else "STOP NOT CONFIRMED: check https://modal.com/apps now."
        )
        return 0 if gone else 1
    return status()


if __name__ == "__main__":
    sys.exit(main())
