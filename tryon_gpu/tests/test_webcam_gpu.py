"""scripts/webcam_gpu.py turns the GPU off and leaves the app deployed (ADR 0040, option D).

Its stop() once ran `modal app stop`, which undeploys the app: from 2026-12-20 to 2026-12-25 every
webcam session in the shop failed with REALTIME_PROVIDER_ERROR. The Modal CLI is faked here, with
the JSON that `modal container list --json` and `modal app list --json` print (Modal 1.7.1).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "webcam_gpu.py"
STARTED = "2026-12-25 14:00:00+07:00"
OURS = {
    "container_id": "ta-ours",
    "app_id": "ap-1",
    "app_name": "mirra-wearact-live",
    "start_time": STARTED,
}
OTHER = {
    "container_id": "ta-other",
    "app_id": "ap-2",
    "app_name": "novel-translator",
    "start_time": STARTED,
}


def app(name: str, state: str) -> dict[str, str | None]:
    return {
        "app_id": f"ap-{name}",
        "description": name,
        "state": state,
        "tasks": "0",
        "created_at": STARTED,
        "stopped_at": None,
    }


def answer(stdout: str, code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["uvx", "modal"], code, stdout, "")


class FakeModal:
    """Answers the CLI calls the script makes and records them. `listings` are the successive
    answers to `container list` (the last one repeats); None is a CLI that cannot reach Modal."""

    def __init__(
        self,
        listings: list[list[dict[str, str]]] | None,
        apps: list[dict[str, str | None]] | None = None,
        deploy_code: int = 0,
    ) -> None:
        self.calls: list[tuple[str, ...]] = []
        self._listings = listings
        self._apps = apps
        self._deploy_code = deploy_code

    def __call__(self, *args: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        if args[:2] == ("container", "list"):
            if self._listings is None:
                return answer("", code=1)
            rows = self._listings.pop(0) if len(self._listings) > 1 else self._listings[0]
            return answer(json.dumps(rows))
        if args[:2] == ("app", "list"):
            return answer("", code=1) if self._apps is None else answer(json.dumps(self._apps))
        if args[0] == "deploy":
            return answer("", code=self._deploy_code)
        return answer("")

    def stopped(self) -> list[str]:
        return [call[-1] for call in self.calls if call[:2] == ("container", "stop")]

    def undeployed(self) -> bool:
        return any(call[:2] == ("app", "stop") for call in self.calls)


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("webcam_gpu", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    return module


def use(monkeypatch: pytest.MonkeyPatch, script: ModuleType, modal: FakeModal) -> FakeModal:
    monkeypatch.setattr(script, "modal", modal)
    return modal


def test_stop_stops_only_our_containers_and_keeps_the_app(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    modal = use(monkeypatch, script, FakeModal([[OURS, OTHER], [OTHER]]))

    assert script.stop() is True
    assert modal.stopped() == ["ta-ours"]
    # Graceful: a cancelled request is rescheduled, and that would start the GPU again.
    assert ("container", "stop", "--graceful", "--yes", "ta-ours") in modal.calls
    assert not modal.undeployed()


def test_stop_waits_for_a_running_session_to_finish(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    modal = use(monkeypatch, script, FakeModal([[OURS], [OURS], [OURS], []]))

    assert script.stop() is True
    assert modal.stopped() == ["ta-ours"]


def test_stop_owns_up_to_a_container_that_stays(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    modal = use(monkeypatch, script, FakeModal([[OURS]]))

    assert script.stop() is False
    assert modal.stopped() == ["ta-ours"]
    assert not modal.undeployed()


def test_stop_without_modal_is_not_confirmed(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    modal = use(monkeypatch, script, FakeModal(None))

    assert script.stop() is False
    assert modal.stopped() == []
    assert not modal.undeployed()


def test_on_after_a_failed_deploy_still_only_stops_the_gpu(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    modal = use(monkeypatch, script, FakeModal([[]], deploy_code=1))

    assert script.on(1) == 1
    assert ("container", "list", "--json") in modal.calls
    assert not modal.undeployed()


def test_status_says_when_the_app_is_not_deployed(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    apps = [app("novel-translator", "deployed"), app("mirra-wearact-live", "stopped")]
    use(monkeypatch, script, FakeModal([[]], apps))

    assert script.status() == 1
    assert "NOT DEPLOYED" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("listing", "said"), [([OURS], "Deployed, GPU running"), ([OTHER], "Deployed, GPU off")]
)
def test_status_of_a_deployed_app(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    listing: list[dict[str, str]],
    said: str,
) -> None:
    use(monkeypatch, script, FakeModal([listing], [app("mirra-wearact-live", "deployed")]))

    assert script.status() == 0
    assert capsys.readouterr().out.strip() == said


def test_status_when_modal_cannot_be_asked(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use(monkeypatch, script, FakeModal([[]], apps=None))

    assert script.status() == 1
    assert "Could not ask Modal" in capsys.readouterr().out
