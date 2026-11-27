from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from satim.api.accounts import Accounts, User
from satim.api.deps import get_db
from satim.api.notifications import Notifier, mask_email, mask_phone
from satim.api.schemas import Contact, ContactIn, ContactList, NotificationPage
from satim.api.security import current_user, get_accounts
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

router = APIRouter(tags=["notifications"])
ContactId = Path(ge=1, le=10**9)


def get_notifier(request: Request) -> Notifier:
    return request.app.state.notifier


def _shown(c: dict) -> Contact:
    return Contact(
        contact_id=c["id"],
        name=c["name"],
        email_masked=mask_email(c["email"]),
        phone_masked=mask_phone(c["phone"]),
        category=c["category"],
        channels=c["channels"],
        min_criticality=c["min_criticality"],
    )


def _allowed(user: User, category: str | None) -> bool:
    """The supervisor manages every contact; a manager only those of their category."""
    return user.role == "supervisor" or category == user.category


def _own(notifier: Notifier, user: User, contact_id: int) -> dict:
    c = notifier.contact(contact_id)
    if c is None:
        raise HTTPException(404, "Contact not found.")
    if not _allowed(user, c["category"]):
        raise HTTPException(403, "You can only manage contacts of your own category.")
    return c


@router.get("/contacts", response_model=ContactList, summary="Alert contacts (signed in)")
def list_contacts(
    user: User = Depends(current_user), notifier: Notifier = Depends(get_notifier)
) -> ContactList:
    return ContactList(
        items=[_shown(c) for c in notifier.contacts() if _allowed(user, c["category"])]
    )


@router.post("/contacts", response_model=Contact, status_code=201, summary="Add an alert contact")
def add_contact(
    body: ContactIn,
    user: User = Depends(current_user),
    notifier: Notifier = Depends(get_notifier),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Contact:
    c = body.model_dump()
    if find_forbidden(c["name"]) or contains_pan(c["name"]):
        raise HTTPException(422, "The name uses words or numbers that are not allowed.")
    known = {k for (k,) in con.execute("SELECT DISTINCT category FROM merchants").fetchall()}
    if c["category"] is not None and c["category"] not in known:
        raise HTTPException(422, "Unknown category.")
    if not _allowed(user, c["category"]):
        raise HTTPException(403, "You can only add contacts for your own category.")
    saved = notifier.add_contact(c, user.username)
    accounts.record(user, "contact_added", f"contact {saved['id']}")
    return _shown(saved)


@router.delete("/contacts/{contact_id}", status_code=204, summary="Delete an alert contact")
def delete_contact(
    contact_id: int = ContactId,
    user: User = Depends(current_user),
    notifier: Notifier = Depends(get_notifier),
    accounts: Accounts = Depends(get_accounts),
) -> None:
    _own(notifier, user, contact_id)
    notifier.delete_contact(contact_id)
    accounts.record(user, "contact_deleted", f"contact {contact_id}")


@router.post(
    "/contacts/{contact_id}/test",
    response_model=NotificationPage,
    status_code=201,
    summary="Send a test message to a contact",
)
def test_contact(
    contact_id: int = ContactId,
    user: User = Depends(current_user),
    notifier: Notifier = Depends(get_notifier),
) -> NotificationPage:
    ids = notifier.test(_own(notifier, user, contact_id))
    items, total = notifier.messages(None, ids, 1, 10)
    return NotificationPage(
        mode=notifier.cfg["mode"], items=items, total=total, page=1, page_size=10
    )


@router.get("/notifications", response_model=NotificationPage, summary="Messages sent or simulated")
def list_messages(
    page: int = Query(1, ge=1, le=100_000),
    page_size: int = Query(50, ge=1, le=200),
    user: User = Depends(current_user),
    notifier: Notifier = Depends(get_notifier),
) -> NotificationPage:
    categories = None if user.role == "supervisor" else {user.category}
    items, total = notifier.messages(categories, None, page, page_size)
    return NotificationPage(
        mode=notifier.cfg["mode"], items=items, total=total, page=page, page_size=page_size
    )
