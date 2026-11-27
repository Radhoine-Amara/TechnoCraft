from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials

from satim.api.accounts import Accounts, LockedOut, LoginRefused, User
from satim.api.schemas import LoginRequest, LoginResponse, UserInfo
from satim.api.security import bearer, current_user, get_accounts

router = APIRouter(prefix="/auth", tags=["accounts"])


def _info(user: User) -> UserInfo:
    return UserInfo(username=user.username, role=user.role, category=user.category)


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Sign in as the supervisor or a category manager",
    responses={
        401: {"description": "Wrong username or password."},
        429: {"description": "Too many failed attempts; wait before trying again."},
    },
)
def login(
    body: LoginRequest, response: Response, accounts: Accounts = Depends(get_accounts)
) -> LoginResponse:
    try:
        token, expires_at, user = accounts.login(body.username, body.password)
    except LockedOut:
        raise HTTPException(429, "Too many failed attempts. Wait one minute.") from None
    except LoginRefused:
        raise HTTPException(401, "Wrong username or password.") from None
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(token=token, expires_at=expires_at, user=_info(user))


@router.get("/me", response_model=UserInfo, summary="The signed-in user")
def me(user: User = Depends(current_user)) -> UserInfo:
    return _info(user)


@router.post("/logout", status_code=204, summary="End the session")
def logout(
    _: User = Depends(current_user),
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    accounts: Accounts = Depends(get_accounts),
) -> None:
    accounts.logout(credentials.credentials)
