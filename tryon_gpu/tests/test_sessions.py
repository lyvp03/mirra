import pytest

from tryon_gpu.sessions import Busy, NotFound, SessionManager, Unavailable


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def manager(clock: Clock) -> SessionManager:
    return SessionManager(clock, connect_timeout=30.0)


def test_one_session_at_a_time(manager: SessionManager) -> None:
    first = manager.open("tops", 20, b"g")
    with pytest.raises(Busy):
        manager.open("tops", 20, b"g")
    manager.end(first.id, "ended_by_service")
    assert manager.open("tops", 20, b"g").id != first.id


def test_end_is_idempotent_and_keeps_first_reason(manager: SessionManager, clock: Clock) -> None:
    session = manager.open("tops", 20, b"garment")
    manager.end(session.id, "time_up")
    clock.t += 5
    again = manager.end(session.id, "disconnected")
    assert again.end_reason == "time_up"
    assert again.ended_at == 100.0
    assert again.garment == b""


def test_unknown_session(manager: SessionManager) -> None:
    with pytest.raises(NotFound):
        manager.get("nope")
    with pytest.raises(NotFound):
        manager.end("nope", "x")


def test_connect_only_once(manager: SessionManager) -> None:
    session = manager.open("tops", 20, b"g")
    manager.connect(session.id)
    with pytest.raises(Unavailable):
        manager.connect(session.id)


def test_connect_after_end(manager: SessionManager) -> None:
    session = manager.open("tops", 20, b"g")
    manager.end(session.id, "ended_by_service")
    with pytest.raises(Unavailable):
        manager.connect(session.id)


def test_unconnected_session_expires(manager: SessionManager, clock: Clock) -> None:
    session = manager.open("tops", 20, b"g")
    clock.t += 29.9
    manager.expire()
    assert not session.ended
    clock.t += 0.1
    manager.open("tops", 20, b"g")  # the slot was freed
    assert session.end_reason == "no_connection"


def test_connected_session_does_not_expire(manager: SessionManager, clock: Clock) -> None:
    session = manager.open("tops", 20, b"g")
    manager.connect(session.id)
    clock.t += 60
    manager.expire()
    assert not session.ended


def test_used_seconds_from_first_output_rounded_up_and_clamped(
        manager: SessionManager, clock: Clock) -> None:
    session = manager.open("tops", 10, b"g")
    clock.t += 8  # waiting for the model is not charged
    assert session.used_seconds(clock()) == 0
    manager.mark_output(session)
    clock.t += 3.2
    manager.mark_output(session)  # only the first output counts
    assert session.used_seconds(clock()) == 4
    assert not manager.time_up(session)
    assert manager.seconds_left(session) == pytest.approx(6.8)
    clock.t += 7
    assert manager.time_up(session)
    assert session.used_seconds(clock()) == 10
    manager.end(session.id, "time_up")
    clock.t += 100
    assert session.used_seconds(clock()) == 10


def test_ended_sessions_pruned_after_an_hour(manager: SessionManager, clock: Clock) -> None:
    old = manager.open("tops", 10, b"g")
    manager.end(old.id, "time_up")
    clock.t += 3601
    manager.end(manager.open("tops", 10, b"g").id, "time_up")
    with pytest.raises(NotFound):
        manager.get(old.id)
