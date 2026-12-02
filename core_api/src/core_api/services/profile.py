"""ProfileService (B6 3-1; UC04): the own account, its password and its address book.

Every method is one unit of work. Changing the password ends every session and password link and
opens a new session, since core cannot tell which session asked (plan C4 rule 3).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from core_api.core.errors import AppError, FieldError
from core_api.core.security import CurrentUser
from core_api.core.uow import UnitOfWork
from core_api.domain.accounts import PasswordPolicy, UserStatus
from core_api.domain.addresses import AddressBook, DefaultChange
from core_api.models.addresses import Address
from core_api.repositories.addresses import AddressRepository
from core_api.repositories.admin_units import AdminUnitRepository
from core_api.repositories.identity import UserRepository
from core_api.schemas.identity import (
    AddressCmd,
    AddressOut,
    AddressPatchCmd,
    UpdateMeCmd,
    UserOut,
)
from core_api.services.auth import (
    AuthDeps,
    TokenPair,
    end_sessions_and_links,
    open_session,
    user_out,
    wrong_password,
)


class ProfileService:
    def __init__(
        self, deps: AuthDeps, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._deps = deps
        self._clock = clock
        self._policy = PasswordPolicy()
        self._book = AddressBook()

    async def get_me(self, user: CurrentUser) -> UserOut:
        async with self._deps.uow_factory() as uow:
            account = await UserRepository(uow.session).get(user.id)
            if account is None:
                raise _gone()
            return user_out(account)

    async def update_me(self, user: CurrentUser, cmd: UpdateMeCmd) -> UserOut:
        async with self._deps.uow_factory() as uow:
            account = await UserRepository(uow.session).get(user.id)
            if account is None:
                raise _gone()
            if cmd.full_name is not None:
                account.full_name = cmd.full_name
            if "phone" in cmd.model_fields_set:
                account.phone = cmd.phone
            out = user_out(account)
            await uow.commit()
        return out

    async def change_password(
        self, user: CurrentUser, current: str, new: str, ip: str = "unknown"
    ) -> TokenPair:
        """A wrong current password counts in LoginThrottle for the account's e-mail, so this
        route cannot be used to guess (plan C4 rule 3)."""
        if not self._policy.is_strong_enough(new):
            raise AppError("WEAK_PASSWORD", "Use at least 8 characters")
        async with self._deps.uow_factory() as uow:
            account = await UserRepository(uow.session).get(user.id)
            if account is None:
                raise _gone()
            email, stored = account.email, account.password_hash
        await self._deps.throttle.check(email, ip)
        # No connection is held while hashing, which is slow on purpose.
        if stored is None or not await self._deps.hasher.verify(current, stored):
            raise await wrong_password(self._deps.throttle, email, ip)
        new_hash = await self._deps.hasher.hash(new)
        async with self._deps.uow_factory() as uow:
            account = await UserRepository(uow.session).lock(user.id)
            if account is None:
                raise _gone()
            if account.password_hash != stored:  # changed while it was checked
                raise await wrong_password(self._deps.throttle, email, ip)
            await self._deps.throttle.reset(email)
            if account.status != UserStatus.ACTIVE:
                raise AppError("ACCOUNT_LOCKED", "The account is locked")
            account.password_hash = new_hash
            await end_sessions_and_links(uow, account, self._clock())
            pair = await open_session(uow, account, self._deps.signer, self._clock)
            await uow.commit()
        return pair

    # ------------------------------------------------------------------ UC04.2, UC04.3
    # Writes lock the account first (as plan C1 rule 9), so two tabs cannot pass the limit or
    # leave the book without exactly one default.

    async def list_addresses(self, user: CurrentUser) -> list[AddressOut]:
        async with self._deps.uow_factory() as uow:
            found = await AddressRepository(uow.session).list_by_user(user.id)
            return await _named(uow, found)

    async def add_address(self, user: CurrentUser, cmd: AddressCmd) -> AddressOut:
        async with self._deps.uow_factory() as uow:
            await self._lock(uow, user)
            repo = AddressRepository(uow.session)
            count = await repo.count_by_user(user.id)
            if not self._book.can_add(count):
                raise AppError("ADDRESS_LIMIT_REACHED", "An address book holds 5 addresses")
            await _check_ward(uow, cmd.ward_code, cmd.province_code)
            is_default = self._book.default_on_add(count, cmd.is_default)
            if is_default:
                await repo.clear_default(user.id)
            address = Address(
                user_id=user.id,
                receiver_name=cmd.receiver_name,
                phone=cmd.phone,
                ward_code=cmd.ward_code,
                street=cmd.street,
                is_default=is_default,
            )
            await repo.add(address)
            [out] = await _named(uow, [address])
            await uow.commit()
        return out

    async def update_address(self, user: CurrentUser, id: UUID, cmd: AddressPatchCmd) -> AddressOut:
        async with self._deps.uow_factory() as uow:
            await self._lock(uow, user)
            repo = AddressRepository(uow.session)
            address = await repo.get_owned(user.id, id)
            if address is None:
                raise AppError("NOT_FOUND", "No such address")
            change = self._book.default_change(address.is_default, cmd.is_default)
            if change is DefaultChange.REFUSED:
                raise AppError(
                    "VALIDATION_ERROR",
                    "Make another address the default instead",
                    errors=[FieldError("is_default", "the book keeps one default address")],
                )
            if cmd.ward_code is not None and cmd.province_code is not None:
                await _check_ward(uow, cmd.ward_code, cmd.province_code)
                address.ward_code = cmd.ward_code
            for field in ("receiver_name", "phone", "street"):
                value = getattr(cmd, field)
                if value is not None:
                    setattr(address, field, value)
            if change is DefaultChange.MAKE_DEFAULT:
                await repo.clear_default(user.id)
                await uow.session.flush()  # the old default is cleared before the new one
                address.is_default = True
            await uow.session.flush()
            [out] = await _named(uow, [address])
            await uow.commit()
        return out

    async def delete_address(self, user: CurrentUser, id: UUID) -> None:
        """Deleting the default hands it to the newest remaining address (plan C4 rule 1).
        Orders keep their own copy of the address (UC04.2)."""
        async with self._deps.uow_factory() as uow:
            await self._lock(uow, user)
            repo = AddressRepository(uow.session)
            address = await repo.get_owned(user.id, id)
            if address is None:
                raise AppError("NOT_FOUND", "No such address")
            was_default = address.is_default
            await repo.delete(address)
            if was_default:
                remaining = await repo.list_by_user(user.id)
                heir = self._book.next_default((a.id, a.created_at) for a in remaining)
                for other in remaining:
                    if other.id == heir:
                        other.is_default = True
            await uow.commit()

    async def _lock(self, uow: UnitOfWork, user: CurrentUser) -> None:
        if await UserRepository(uow.session).lock(user.id) is None:
            raise _gone()


async def _check_ward(uow: UnitOfWork, ward_code: str, province_code: str) -> None:
    found = await AdminUnitRepository(uow.session).ward_in_province(ward_code, province_code)
    if found is None:
        raise AppError(
            "INVALID_WARD",
            "The ward does not exist or lies in another province",
            errors=[FieldError("ward_code", "not a ward of this province")],
        )


async def _named(uow: UnitOfWork, addresses: Sequence[Address]) -> list[AddressOut]:
    """Addresses with the names of their ward and province."""
    units = AdminUnitRepository(uow.session)
    wards = await units.get_wards([a.ward_code for a in addresses])
    provinces = await units.province_names([w.province_code for w in wards.values()])
    out = []
    for address in addresses:
        ward = wards[address.ward_code]
        out.append(
            AddressOut(
                id=address.id,
                receiver_name=address.receiver_name,
                phone=address.phone,
                province_code=ward.province_code,
                province_name=provinces[ward.province_code],
                ward_code=ward.code,
                ward_name=ward.name,
                street=address.street,
                is_default=address.is_default,
            )
        )
    return out


def _gone() -> AppError:
    return AppError("UNAUTHENTICATED", "The account no longer exists")
