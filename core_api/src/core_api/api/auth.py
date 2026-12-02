"""/api/v1/auth, /me and the JWKS (B5 2-1, 3-1).

The refresh token travels only in an HttpOnly cookie sent to /api/v1/auth.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from core_api.api.deps import (
    AuthDep,
    UserDep,
    client_ip,
    get_profile_service,
    get_signer,
    limit_sign_in,
    require_role,
)
from core_api.core.errors import AppError
from core_api.core.security import CurrentUser, TokenSigner
from core_api.domain.roles import Role
from core_api.schemas.identity import (
    ChangePasswordIn,
    EmailIn,
    LoginIn,
    RegisterCmd,
    ResetPasswordIn,
    SetPasswordIn,
    TokenIn,
    TokenOut,
    UpdateMeCmd,
    UserOut,
)
from core_api.services.auth import TokenPair
from core_api.services.profile import ProfileService

REFRESH_COOKIE = "mirra_refresh"
COOKIE_PATH = "/api/v1/auth"  # B5 2-1

router = APIRouter(prefix="/auth", tags=["auth"])
public = APIRouter(tags=["account"])
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]
ProfileDep = Annotated[ProfileService, Depends(get_profile_service)]
LIMITED = [Depends(limit_sign_in)]


def _set_cookie(response: Response, pair: TokenPair) -> TokenOut:
    response.set_cookie(
        REFRESH_COOKIE,
        pair.refresh_token,
        max_age=pair.refresh_max_age,
        path=COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(access_token=pair.access_token, expires_in=pair.expires_in)


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE, path=COOKIE_PATH, secure=True, httponly=True, samesite="strict"
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, dependencies=LIMITED)
async def register(body: RegisterCmd, auth: AuthDep) -> UserOut:
    return await auth.register(body)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT, dependencies=LIMITED)
async def verify_email(body: TokenIn, auth: AuthDep) -> None:
    await auth.verify_email(body.token)


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED, dependencies=LIMITED)
async def resend_verification(
    auth: AuthDep, user: Annotated[CurrentUser, Depends(require_role(Role.CUSTOMER))]
) -> None:
    await auth.resend_verification(user)


@router.post("/login", dependencies=LIMITED)
async def login(body: LoginIn, request: Request, response: Response, auth: AuthDep) -> TokenOut:
    pair = await auth.login(body.email, body.password, client_ip(request))
    return _set_cookie(response, pair)


@router.post("/refresh")
async def refresh(response: Response, auth: AuthDep, token: RefreshCookie = None) -> TokenOut:
    if not token:
        raise AppError("UNAUTHENTICATED", "No refresh token")
    try:
        pair = await auth.refresh(token)
    except AppError as exc:
        dropped = Response()
        _clear_cookie(dropped)  # the browser must stop sending a dead token
        exc.headers["set-cookie"] = dropped.headers["set-cookie"]
        raise
    return _set_cookie(response, pair)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response, auth: AuthDep, user: UserDep, token: RefreshCookie = None
) -> None:
    if token:
        await auth.logout(token)
    _clear_cookie(response)


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED, dependencies=LIMITED)
async def forgot_password(body: EmailIn, auth: AuthDep) -> None:
    await auth.forgot_password(body.email)


@router.post("/password/reset", status_code=status.HTTP_204_NO_CONTENT, dependencies=LIMITED)
async def reset_password(body: ResetPasswordIn, auth: AuthDep) -> None:
    await auth.reset_password(body.token, body.new_password)


@router.post("/password/set", status_code=status.HTTP_204_NO_CONTENT, dependencies=LIMITED)
async def set_password(body: SetPasswordIn, auth: AuthDep) -> None:
    await auth.set_password(body.token, body.password)


@public.get("/me")
async def me(user: UserDep, profile: ProfileDep) -> UserOut:
    return await profile.get_me(user)


@public.patch("/me")
async def update_me(body: UpdateMeCmd, user: UserDep, profile: ProfileDep) -> UserOut:
    return await profile.update_me(user, body)


@public.post("/me/password")
async def change_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    user: UserDep,
    profile: ProfileDep,
) -> TokenOut:
    """Ends every session and opens a new one in the answer (plan C4 rule 3)."""
    pair = await profile.change_password(
        user, body.current_password, body.new_password, client_ip(request)
    )
    return _set_cookie(response, pair)


@public.get("/.well-known/jwks.json")
async def jwks(
    response: Response, signer: Annotated[TokenSigner, Depends(get_signer)]
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "public, max-age=600"  # B5 2-2: cached 10 minutes
    return signer.jwks()
