"""HttpCoreApiClient: the real CoreApiClient over HTTP (B3 2-3, BR17, B5 2-5, 3, 4-2).

- `request`: public API under /api/v1, with the end user's own access token (none for a guest).
  The service key goes along too, so core does not count these calls, which all come from one
  address, against its public rate limit (ADR 0018). It grants nothing else: the token alone
  says who the request acts for.
- `internal`: /internal/v1 endpoints with the service key in `X-Service-Key`, never a user token.
Errors keep their meaning for the agent (B7 3-5): a core problem+json 4xx becomes AppError with
the same code when ai knows it, else the closest generic code by status, the core code kept in
`detail`; 5xx, network errors and unreadable bodies become INTERNAL_ERROR (status 500), which read
tools retry once.
"""

from __future__ import annotations

from typing import Any

import httpx

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import ERROR_CATALOG, AppError

PUBLIC_PREFIX = "/api/v1"  # B5 3

# 4xx codes from core that ai does not know -> generic code by HTTP status.
_CODE_BY_STATUS = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "VALIDATION_ERROR",
    413: "FILE_TOO_LARGE",
    415: "UNSUPPORTED_FILE_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
}


class HttpCoreApiClient(CoreApiClient):
    def __init__(
        self,
        base_url: str,
        service_key: str,
        *,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not base_url:
            raise ValueError("CORE_API_BASE_URL is empty")
        self._service_key = service_key
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self, method: str, path: str, token: str | None, json: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"X-Service-Key": self._service_key} if self._service_key else {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return await self._send(method, f"{PUBLIC_PREFIX}{path}", headers=headers, json=json)

    async def internal(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"X-Service-Key": self._service_key}
        return await self._send("GET", path, headers=headers, params=params)

    async def _send(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = await self._client.request(method.upper(), url, **kwargs)
        except httpx.HTTPError as exc:
            raise AppError("INTERNAL_ERROR", f"core-api unreachable: {type(exc).__name__}") from exc
        if response.is_error:
            raise _app_error(response)
        if response.status_code == 204 or not response.content:
            return {}
        try:
            body = response.json()
        except ValueError as exc:
            raise AppError("INTERNAL_ERROR", "core-api returned a body that is not JSON") from exc
        return body if isinstance(body, dict) else {"items": body}


def _app_error(response: httpx.Response) -> AppError:
    status = response.status_code
    try:
        problem = response.json()
    except ValueError:
        problem = {}
    if not isinstance(problem, dict):
        problem = {}
    core_code = str(problem.get("code") or f"HTTP_{status}")
    detail = (
        f"{core_code}: {problem.get('detail') or problem.get('title') or response.reason_phrase}"
    )
    if status >= 500:
        return AppError("INTERNAL_ERROR", f"core-api {status}: {detail}")
    if core_code in ERROR_CATALOG:
        return AppError(core_code, detail)
    return AppError(_CODE_BY_STATUS.get(status, "VALIDATION_ERROR"), detail)
