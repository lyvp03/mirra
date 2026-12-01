"""PasswordHasher (B6 3-1), Argon2id (B4). Hashing is slow on purpose, so it runs in a thread."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

import argon2
from argon2.exceptions import InvalidHashError, VerificationError


class PasswordHasher(ABC):
    @abstractmethod
    async def hash(self, password: str) -> str: ...

    @abstractmethod
    async def verify(self, password: str, hashed: str) -> bool: ...


class Argon2Hasher(PasswordHasher):
    def __init__(self) -> None:
        self._argon2 = argon2.PasswordHasher()  # Argon2id with the library's current parameters

    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(self._argon2.hash, password)

    async def verify(self, password: str, hashed: str) -> bool:
        try:
            return await asyncio.to_thread(self._argon2.verify, hashed, password)
        except (VerificationError, InvalidHashError):
            return False
