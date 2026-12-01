"""PasswordHasher (B6 3-1), Argon2id (B4).

Hashing is slow and needs 64 MiB on purpose, so it runs on a few threads of its own: many
sign-ins at once queue up, and other work that needs threads (name lookups) is not delayed.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import argon2
from argon2.exceptions import InvalidHashError, VerificationError

HASH_THREADS = 4


class PasswordHasher(ABC):
    @abstractmethod
    async def hash(self, password: str) -> str: ...

    @abstractmethod
    async def verify(self, password: str, hashed: str) -> bool: ...


class Argon2Hasher(PasswordHasher):
    def __init__(self) -> None:
        self._argon2 = argon2.PasswordHasher()  # Argon2id with the library's current parameters
        self._threads = ThreadPoolExecutor(HASH_THREADS, thread_name_prefix="argon2")

    async def hash(self, password: str) -> str:
        return await self._run(self._argon2.hash, password)

    async def verify(self, password: str, hashed: str) -> bool:
        try:
            return await self._run(self._argon2.verify, hashed, password)
        except (VerificationError, InvalidHashError):
            return False

    async def _run[T](self, function: Callable[..., T], *args: str) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._threads, function, *args)
