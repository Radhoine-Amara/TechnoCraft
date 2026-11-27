"""Who is calling: dependencies that turn an ``Authorization: Bearer`` token into a user."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from satim.api.accounts import Accounts, User

bearer = HTTPBearer(auto_error=False, description="Token returned by POST /auth/login.")


def get_accounts(request: Request) -> Accounts:
    return request.app.state.accounts


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    accounts: Accounts = Depends(get_accounts),
) -> User:
    user = accounts.user_for(credentials.credentials) if credentials else None
    if user is None:
        raise HTTPException(401, "Sign in to do this.")
    return user


def require_supervisor(user: User = Depends(current_user)) -> User:
    if user.role != "supervisor":
        raise HTTPException(403, "Only the supervisor can do this.")
    return user


def optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    accounts: Accounts = Depends(get_accounts),
) -> User | None:
    """The signed-in user, or None for a visitor (reading never requires signing in)."""
    return accounts.user_for(credentials.credentials) if credentials else None
