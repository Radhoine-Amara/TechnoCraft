from __future__ import annotations

import csv
import io

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import ValidationError

from satim.api.accounts import Accounts, User
from satim.api.deps import get_db
from satim.api.merchant_contacts import MerchantContacts
from satim.api.schemas import (
    MerchantContactIn,
    MerchantContactUpload,
    MerchantContactView,
)
from satim.api.security import current_user, get_accounts, require_supervisor
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

router = APIRouter(tags=["merchant contacts"])
MerchantId = Path(..., max_length=40, description="Merchant id, e.g. `MER-1000`.")
MAX_UPLOAD_BYTES = 1_000_000


def get_contacts(request: Request) -> MerchantContacts:
    return request.app.state.merchant_contacts


def _category(con: duckdb.DuckDBPyConnection, merchant_id: str) -> str | None:
    row = con.execute(
        "SELECT category FROM merchants WHERE merchant_id = ?", [merchant_id]
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Merchant {merchant_id} not found.")
    return row[0]


def _may_edit(user: User, category: str | None) -> bool:
    return user.role == "supervisor" or category == user.category


def _clean(body: MerchantContactIn) -> dict:
    c = body.model_dump()
    if find_forbidden(c["contact_name"]) or contains_pan(c["contact_name"]):
        raise HTTPException(422, "The name uses words or numbers that are not allowed.")
    return c


@router.get(
    "/merchants/{merchant_id}/contact",
    response_model=MerchantContactView,
    summary="Who to call at this merchant (signed in)",
)
def get_contact(
    merchant_id: str = MerchantId,
    user: User = Depends(current_user),
    store: MerchantContacts = Depends(get_contacts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> MerchantContactView:
    category = _category(con, merchant_id)
    return MerchantContactView(
        merchant_id=merchant_id,
        contact=store.get(merchant_id),
        editable=_may_edit(user, category),
    )


@router.put(
    "/merchants/{merchant_id}/contact",
    response_model=MerchantContactView,
    summary="Set the merchant's contact (supervisor, or the manager of its category)",
)
def save_contact(
    body: MerchantContactIn,
    merchant_id: str = MerchantId,
    user: User = Depends(current_user),
    store: MerchantContacts = Depends(get_contacts),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> MerchantContactView:
    category = _category(con, merchant_id)
    contact = _clean(body)
    if not _may_edit(user, category):
        raise HTTPException(403, "You can only change merchants of your own category.")
    saved = store.save(merchant_id, contact, user.username)
    accounts.record(user, "merchant_contact_saved", merchant_id)
    return MerchantContactView(merchant_id=merchant_id, contact=saved, editable=True)


@router.delete("/merchants/{merchant_id}/contact", status_code=204, summary="Remove the contact")
def delete_contact(
    merchant_id: str = MerchantId,
    user: User = Depends(current_user),
    store: MerchantContacts = Depends(get_contacts),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> None:
    if not _may_edit(user, _category(con, merchant_id)):
        raise HTTPException(403, "You can only change merchants of your own category.")
    store.delete(merchant_id)
    accounts.record(user, "merchant_contact_deleted", merchant_id)


@router.post(
    "/merchant-contacts/upload",
    response_model=MerchantContactUpload,
    summary="Load merchant contacts from a CSV (supervisor)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"text/csv": {"schema": {"type": "string"}}},
            "description": "Columns merchant_id, contact_name, email, phone; `row` counts from 0.",
        }
    },
)
async def upload_contacts(
    request: Request,
    user: User = Depends(require_supervisor),
    store: MerchantContacts = Depends(get_contacts),
    accounts: Accounts = Depends(get_accounts),
    con: duckdb.DuckDBPyConnection = Depends(get_db),
) -> MerchantContactUpload:
    data = await request.body()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The file is larger than 1 MB.")
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    except UnicodeDecodeError:
        raise HTTPException(422, "The file must be UTF-8 text (CSV).") from None
    needed = {"merchant_id", "contact_name", "email", "phone"}
    if not needed <= set(reader.fieldnames or []):
        raise HTTPException(422, "Columns needed: merchant_id, contact_name, email, phone.")
    known = {m for (m,) in con.execute("SELECT merchant_id FROM merchants").fetchall()}
    saved, skipped, rejected = 0, 0, []
    for i, row in enumerate(reader):
        merchant = (row["merchant_id"] or "").strip()
        if not any((row[k] or "").strip() for k in ("contact_name", "email", "phone")):
            skipped += 1  # an empty template row: nothing to save, not an error
            continue
        if merchant not in known:
            rejected.append({"row": i, "reason": "Unknown merchant."})
            continue
        try:
            body = MerchantContactIn(
                contact_name=(row["contact_name"] or "").strip(),
                email=(row["email"] or "").strip() or None,
                phone=(row["phone"] or "").strip() or None,
            )
            contact = _clean(body)
        except (ValidationError, HTTPException):
            rejected.append({"row": i, "reason": "Invalid email or phone, or a missing name."})
            continue
        store.save(merchant, contact, user.username)
        saved += 1
    accounts.record(user, "merchant_contacts_uploaded", f"{saved} saved")
    return MerchantContactUpload(saved=saved, skipped=skipped, rejected=rejected)
