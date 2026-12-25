"""WebcamService (B6 4-3, 5-5, UC33).

The budget of webcam seconds is shared by everybody, so a session reserves its full length under
one advisory lock before the provider is called, and settles to the used seconds when it ends.
Snapshots become completed try-on jobs, so they appear in the history (UC33.1, BR16).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.image_fetcher import ImageFetcher
from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import ProviderSession, RealtimeTryOnProvider
from ai_service.core.cost import CostGuard, CostRecorder, CostRef, Feature
from ai_service.core.errors import AppError
from ai_service.core.security import CurrentUser
from ai_service.core.settings_provider import SettingsProvider
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import next_local_midnight, usage_window_start
from ai_service.domain.images import EXTENSIONS, ImageRejected, ImageValidator
from ai_service.domain.outfit import TOP, SetRule, SetRuleViolation, VariantInfo
from ai_service.domain.roles import Role
from ai_service.domain.search import SourceType, product_lead
from ai_service.domain.tryon import JobKind, JobStatus, OutfitComposer
from ai_service.domain.webcam import (
    DAILY_LIMIT,
    SessionStatus,
    WebcamBudgetPolicy,
    WebcamLimits,
    garment_kind,
    garment_prompt,
)
from ai_service.models.tryon import TryOnJob
from ai_service.models.webcam import WebcamSession
from ai_service.repositories.search_document import SearchDocumentRepository
from ai_service.repositories.tryon import PhotoConsentRepository, TryOnJobRepository
from ai_service.repositories.webcam import WebcamSessionRepository
from ai_service.schemas.tryon import TryOnJobOut
from ai_service.schemas.webcam import AvailabilityOut, WebcamSessionOut

logger = logging.getLogger(__name__)

# One lock for the whole system: two customers cannot reserve the same last seconds (B6 4-3).
WEBCAM_BUDGET_LOCK = int.from_bytes(
    hashlib.blake2b(b"webcam-budget", digest_size=8).digest(), "big", signed=True
)
SWEEP_GRACE = timedelta(seconds=10)  # plan 2.3
# A shopper warms the provider at most this often (ADR 0040 item 5, option C).
WARM_INTERVAL = timedelta(minutes=2)
DEFAULT_LIMITS = WebcamLimits(session_seconds=20, daily_sessions=1, budget_seconds=250)
DEFAULT_TERMS_VERSION = "2026-12"


@dataclass(frozen=True)
class WebcamDeps:
    uow_factory: Callable[[], UnitOfWork]
    core: CoreApiClient
    provider: RealtimeTryOnProvider
    fetcher: ImageFetcher
    storage: ObjectStorage
    settings: SettingsProvider
    costs: CostRecorder
    guard: CostGuard
    validator: ImageValidator
    bucket: str = "tryon"


class WebcamService:
    def __init__(
        self, deps: WebcamDeps, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._deps = deps
        self._clock = clock
        self._policy = WebcamBudgetPolicy()
        self._set_rule = SetRule()
        self._composer = OutfitComposer()
        # Last warm-up per user. In memory: one ai-service process, and a lost entry only
        # allows one more warm-up.
        self._warmed: dict[UUID, datetime] = {}
        self._warming: set[asyncio.Task[None]] = set()

    # ------------------------------------------------------------------ rules

    async def _require_user(self, user: CurrentUser) -> None:
        if user.role is not Role.CUSTOMER:
            raise AppError("FORBIDDEN", "Webcam try-on is for customers")
        if not user.email_verified:
            raise AppError("EMAIL_NOT_VERIFIED", "Verify your e-mail first")
        if not await self._deps.settings.get("webcam.enabled", True):
            raise AppError("FEATURE_DISABLED", "Webcam try-on is switched off")

    async def _require_consent(self, user: CurrentUser) -> None:
        version = str(await self._deps.settings.get("tryon.terms_version", DEFAULT_TERMS_VERSION))
        async with self._deps.uow_factory() as uow:
            if await PhotoConsentRepository(uow.session).get(user.id, version) is None:
                raise AppError("CONSENT_REQUIRED", f"Accept photo terms {version} first")

    async def _limits(self) -> WebcamLimits:
        get = self._deps.settings.get
        return WebcamLimits(
            session_seconds=await get("webcam.session_seconds", DEFAULT_LIMITS.session_seconds),
            daily_sessions=await get("webcam.daily_sessions", DEFAULT_LIMITS.daily_sessions),
            budget_seconds=await get("webcam.budget_seconds", DEFAULT_LIMITS.budget_seconds),
        )

    def _day_start(self) -> datetime:
        start = usage_window_start(Role.CUSTOMER, self._clock())
        assert start is not None
        return start

    # ------------------------------------------------------------------ availability

    async def availability(self, user: CurrentUser) -> AvailabilityOut:
        await self._require_user(user)
        limits = await self._limits()
        async with self._deps.uow_factory() as uow:
            sessions = WebcamSessionRepository(uow.session)
            today = await sessions.count_today(user.id, self._day_start())
            spent = await sessions.sum_used() + await sessions.sum_open_reserved()
        status = await self._deps.guard.status(self._clock())
        has_session = today < limits.daily_sessions
        has_budget = (
            spent + limits.session_seconds <= limits.budget_seconds and not status.exhausted
        )
        return AvailabilityOut(
            available=has_session and has_budget,
            has_session_today=has_session,
            has_budget=has_budget,
            session_seconds=limits.session_seconds,
            provider=self._deps.provider.model_id.partition(":")[0],
        )

    # ------------------------------------------------------------------ warm-up

    async def warm(self, user: CurrentUser) -> None:
        """The webcam box opened: start a cold provider while the shopper reads it (ADR 0040
        item 5, option C). It opens no session and reserves nothing; it is skipped when the
        shopper could not open a session anyway, or warmed less than WARM_INTERVAL ago."""
        now = self._clock()
        last = self._warmed.get(user.id)
        if last is not None and now - last < WARM_INTERVAL:
            return
        if not (await self.availability(user)).available:
            return
        self._warmed = {k: v for k, v in self._warmed.items() if now - v < WARM_INTERVAL}
        self._warmed[user.id] = now
        task = asyncio.create_task(self._warm_provider())
        self._warming.add(task)
        task.add_done_callback(self._warming.discard)

    async def _warm_provider(self) -> None:
        try:
            await self._deps.provider.warm()
        except Exception:
            logger.exception("Realtime provider warm-up failed")

    # ------------------------------------------------------------------ open and end

    async def open_session(self, user: CurrentUser, variant_ids: list[UUID]) -> WebcamSessionOut:
        await self._require_user(user)
        await self._require_consent(user)
        await self._deps.guard.ensure_available(Feature.WEBCAM, self._clock())
        infos = await self._items(variant_ids)
        reference = await self._reference_image(infos)
        prompt = garment_prompt(infos, await self._set_kinds(infos))
        session = await self._reserve(user, infos)
        try:
            provider_session = await self._deps.provider.create_session(
                reference, session.max_seconds, prompt=prompt
            )
        except Exception as exc:
            logger.exception("Realtime provider refused session %s", session.id)
            await self._close(session.id, SessionStatus.CLOSED, 0)  # the reservation returns
            raise AppError("REALTIME_PROVIDER_ERROR", "Cannot open a session now") from exc
        if not await self._attach(session.id, provider_session):
            # Slower than the session itself: the sweeper closed it without knowing the ref.
            await self._stop(provider_session.ref)
            raise AppError("REALTIME_PROVIDER_ERROR", "The provider answered too late")
        return _out(session, provider_session=provider_session.client)

    async def _items(self, variant_ids: list[UUID]) -> list[VariantInfo]:
        """One try-on item, or a valid set; the top first."""
        if len(set(variant_ids)) != len(variant_ids):
            raise AppError("INVALID_SET", "The two items must differ")
        body = await self._deps.core.internal(
            "/internal/v1/variants", {"ids": ",".join(str(i) for i in variant_ids)}
        )
        infos = [VariantInfo.from_core(item) for item in body["items"]]
        if len(infos) != len(variant_ids):
            raise AppError("TRYON_NOT_AVAILABLE", "Unknown product variant")
        if len(infos) == 2:
            try:
                self._set_rule.validate(infos)
            except SetRuleViolation as exc:
                raise AppError(exc.code, exc.detail) from exc
        elif not infos[0].can_try_on:
            raise AppError("TRYON_NOT_AVAILABLE", "This product cannot be tried on")
        return sorted(infos, key=lambda i: i.slot != TOP)

    async def _reference_image(self, infos: list[VariantInfo]) -> bytes:
        """The garment picture sent to the provider (UC32.1 for a set)."""
        urls = list(dict.fromkeys(i.tryon_image_url or "" for i in infos))
        pieces = [await self._deps.fetcher.fetch(url) for url in urls]
        if len(pieces) == 1:
            return pieces[0]
        return await asyncio.to_thread(self._composer.compose, *pieces)

    async def _set_kinds(self, infos: list[VariantInfo]) -> list[str | None]:
        """What the two garments of a set are; [] for one garment, which needs no name.

        Core's variants carry the product's English name only ("Bella Top", B5 4-2), so the kind
        is read from the text the search index keeps of each product."""
        if len(infos) < 2:
            return []
        async with self._deps.uow_factory() as uow:
            texts = await SearchDocumentRepository(uow.session).contents(
                SourceType.PRODUCT, [info.product_id for info in infos]
            )
        kinds = [garment_kind(i.slot, product_lead(texts.get(i.product_id, ""))) for i in infos]
        for info, kind in zip(infos, kinds, strict=True):
            if kind is None:
                # The set still opens, with the general prompt that may leave one garment off.
                logger.warning("Webcam set: no garment kind in the text of %r", info.product_name)
        return kinds

    async def _reserve(self, user: CurrentUser, infos: list[VariantInfo]) -> WebcamSession:
        limits = await self._limits()
        async with self._deps.uow_factory() as uow:
            await uow.advisory_lock(WEBCAM_BUDGET_LOCK)
            sessions = WebcamSessionRepository(uow.session)
            decision = self._policy.can_open(
                await sessions.count_today(user.id, self._day_start()),
                await sessions.sum_used(),
                await sessions.sum_open_reserved(),
                limits,
            )
            if not decision.allowed:
                assert decision.code is not None
                extensions = (
                    {"reset_at": next_local_midnight(self._clock()).isoformat()}
                    if decision.code == DAILY_LIMIT
                    else None
                )
                raise AppError(decision.code, "No webcam session now", extensions=extensions)
            session = await sessions.add(
                WebcamSession(
                    id=uuid4(),
                    user_id=user.id,
                    target={
                        "variant_ids": [str(i.variant_id) for i in infos],
                        "reference_urls": [i.tryon_image_url for i in infos],
                    },
                    max_seconds=limits.session_seconds,
                    status=SessionStatus.OPEN,
                )
            )
            uow.session.expunge(session)  # used after the transaction
            await uow.commit()
        return session

    async def _attach(self, id: UUID, provider_session: ProviderSession) -> bool:
        """Store the provider's ref. False if the session is no longer open."""
        async with self._deps.uow_factory() as uow:
            session = await WebcamSessionRepository(uow.session).get_for_update(id)
            assert session is not None  # sessions are never deleted
            session.provider_session_ref = provider_session.ref
            still_open = session.status == SessionStatus.OPEN
            await uow.commit()
        return still_open

    async def end_session(self, user: CurrentUser, id: UUID, used_seconds: int) -> WebcamSessionOut:
        await self._require_user(user)
        session = await self._open_session_of(user, id)
        reported = None
        if session.provider_session_ref:
            await self._stop(session.provider_session_ref)
            reported = await self._provider_seconds(session.provider_session_ref)
        seconds = self._policy.charge(
            used_seconds if reported is None else reported, session.max_seconds
        )
        closed = await self._close(id, SessionStatus.CLOSED, seconds)
        if closed is None:  # the sweeper was faster
            raise AppError("SESSION_NOT_OPEN", "The session has already ended")
        return _out(closed)

    async def _open_session_of(self, user: CurrentUser, id: UUID) -> WebcamSession:
        async with self._deps.uow_factory() as uow:
            session = await WebcamSessionRepository(uow.session).get(id)
            if session is None or session.user_id != user.id:
                raise AppError("NOT_FOUND", "Session not found")
            if session.status != SessionStatus.OPEN:
                raise AppError("SESSION_NOT_OPEN", "The session has already ended")
            uow.session.expunge(session)
        return session

    async def _stop(self, ref: str) -> None:
        try:
            await self._deps.provider.stop_session(ref)
        except Exception:
            # The session is still charged and closed; the provider ends it at its own limit.
            logger.exception("Cannot stop realtime session %s", ref)

    async def _provider_seconds(self, ref: str) -> int | None:
        try:
            return await self._deps.provider.used_seconds(ref)
        except Exception:
            logger.exception("Cannot read the used seconds of %s", ref)
            return None

    async def _close(self, id: UUID, status: SessionStatus, seconds: int) -> WebcamSession | None:
        """Close an OPEN session once and record its cost. None if it was not open."""
        async with self._deps.uow_factory() as uow:
            session = await WebcamSessionRepository(uow.session).get_for_update(id)
            if session is None or session.status != SessionStatus.OPEN:
                return None
            session.status, session.used_seconds = status, seconds
            session.ended_at = self._clock()
            await uow.session.flush()
            uow.session.expunge(session)
            await uow.commit()
        if seconds > 0:
            await self._deps.costs.record_units(
                Feature.WEBCAM,
                self._deps.provider.model_id,
                seconds,
                CostRef(webcam_session_id=id),
            )
        return session

    # ------------------------------------------------------------------ snapshot, sweep

    async def save_snapshot(self, user: CurrentUser, id: UUID, frame: bytes) -> TryOnJobOut:
        await self._require_user(user)
        session = await self._open_session_of(user, id)
        try:
            content_type = self._deps.validator.content_type(frame)
            clean = await asyncio.to_thread(self._deps.validator.strip_metadata, frame)
        except ImageRejected as exc:
            raise AppError(exc.code, exc.detail) from exc
        job_id = uuid4()
        key = f"results/{user.id}/{job_id}.{EXTENSIONS[content_type]}"
        await self._deps.storage.put(self._deps.bucket, key, clean, content_type)
        async with self._deps.uow_factory() as uow:
            job = await TryOnJobRepository(uow.session).add(
                TryOnJob(
                    id=job_id,
                    user_id=user.id,
                    kind=JobKind.WEBCAM_SNAPSHOT,
                    status=JobStatus.COMPLETED,
                    webcam_session_id=session.id,
                    result_key=key,
                    completed_at=self._clock(),
                )
            )
            created_at, completed_at = job.created_at, job.completed_at
            await uow.commit()
        infos = await self._current(session)
        return TryOnJobOut(
            id=job_id,
            kind=JobKind.WEBCAM_SNAPSHOT,
            status=JobStatus.COMPLETED,
            items=[
                {"variant_id": i.variant_id, "product_name": i.product_name, "color": i.color}
                for i in infos
            ],
            result_url=await self._deps.storage.signed_url(self._deps.bucket, key, 900),
            created_at=created_at,
            completed_at=completed_at,
        )

    async def _current(self, session: WebcamSession) -> list[VariantInfo]:
        ids = ",".join(session.target["variant_ids"])
        body = await self._deps.core.internal("/internal/v1/variants", {"ids": ids})
        return [VariantInfo.from_core(item) for item in body["items"]]

    async def sweep_stale(self, now: datetime | None = None) -> int:
        """Sessions the browser never closed: stopped and charged in full (UC33 7a). A provider
        that starts slowly gets its start-up time on top (ADR 0033)."""
        now = now or self._clock()
        allowance = SWEEP_GRACE + timedelta(seconds=self._deps.provider.startup_seconds)
        async with self._deps.uow_factory() as uow:
            rows = [
                (s.id, s.provider_session_ref, s.max_seconds, s.started_at)
                for s in await WebcamSessionRepository(uow.session).find_open_before(
                    now - SWEEP_GRACE
                )
            ]
        expired = 0
        for id, ref, max_seconds, started_at in rows:
            if now < started_at + timedelta(seconds=max_seconds) + allowance:
                continue
            if ref:
                await self._stop(ref)
            if await self._close(id, SessionStatus.EXPIRED, max_seconds):
                expired += 1
        return expired


def _out(session: WebcamSession, provider_session: dict | None = None) -> WebcamSessionOut:
    return WebcamSessionOut(
        id=session.id,
        status=session.status,
        max_seconds=session.max_seconds,
        used_seconds=session.used_seconds,
        started_at=session.started_at,
        provider_session=provider_session,
    )
