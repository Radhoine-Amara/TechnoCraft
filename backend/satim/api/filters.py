"""Common filters (FR-D5) and their translation into a *parameterised* SQL fragment.

Values only ever travel as bound parameters; the only text spliced into SQL is the table alias,
which comes from repository code, never from a request.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date

from fastapi import Depends, HTTPException, Query

_ALIAS = re.compile(r"^[a-z][a-z0-9_]{0,15}$")
_TEXT = {"max_length": 80}


@dataclass(frozen=True)
class FilterParams:
    date_from: date | None = None
    date_to: date | None = None
    merchant_id: list[str] = field(default_factory=list)
    category: str | None = None
    channel: str | None = None
    status: str | None = None
    as_of: date | None = None  # replay: nothing after this day is visible (feature #3)

    def where(self, alias: str, has_channel: bool) -> tuple[str, list[object]]:
        """SQL predicate for table ``alias`` (needs columns ``day``, ``merchant_id``, ``category``;
        plus ``channel`` and ``status`` when ``has_channel``). Returns ``("TRUE", [])`` if empty."""
        if not _ALIAS.match(alias):
            raise ValueError(f"invalid table alias {alias!r}")
        clauses: list[str] = []
        params: list[object] = []
        if self.date_from is not None:
            clauses.append(f"CAST({alias}.day AS DATE) >= ?")
            params.append(self.date_from)
        if self.date_to is not None:
            clauses.append(f"CAST({alias}.day AS DATE) <= ?")
            params.append(self.date_to)
        if self.as_of is not None:
            clauses.append(f"CAST({alias}.day AS DATE) <= ?")
            params.append(self.as_of)
        if self.merchant_id:
            clauses.append(f"{alias}.merchant_id IN ({', '.join('?' * len(self.merchant_id))})")
            params.extend(self.merchant_id)
        if self.category is not None:
            clauses.append(f"{alias}.category = ?")
            params.append(self.category)
        if has_channel and self.channel is not None:
            clauses.append(f"{alias}.channel = ?")
            params.append(self.channel)
        if has_channel and self.status is not None:
            clauses.append(f"{alias}.status = ?")
            params.append(self.status)
        return (" AND ".join(clauses) or "TRUE"), params

    def with_window(self, start: date, end: date) -> FilterParams:
        return replace(self, date_from=start, date_to=end)


def scoped_filter_params(
    date_from: date | None = Query(None, alias="from", description="First day (inclusive)."),
    date_to: date | None = Query(None, alias="to", description="Last day (inclusive)."),
    category: str | None = Query(
        None, description="Merchant category (see /meta/filters).", **_TEXT
    ),
    channel: str | None = Query(None, description="Channel code, e.g. `pos`.", **_TEXT),
    status: str | None = Query(None, description="Status code, e.g. `declined`.", **_TEXT),
    as_of: date | None = Query(
        None,
        description="Replay: show the data as it was at the end of this day. Later days are "
        "ignored and the default window ends here.",
    ),
) -> FilterParams:
    """Filters for routes whose path already names the merchant (``/merchants/{merchant_id}``)."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "`from` must be on or before `to`.")
    if as_of and date_from and date_from > as_of:
        raise HTTPException(422, "`from` must be on or before `as_of`.")
    return FilterParams(date_from, date_to, [], category, channel, status, as_of)


AS_OF_DESCRIPTION = "Replay: show the record as it was at the end of this day."


def as_of_param(
    as_of: date | None = Query(None, description=AS_OF_DESCRIPTION),
) -> date | None:
    return as_of


def filter_params(
    base: FilterParams = Depends(scoped_filter_params),
    merchant_id: list[str] = Query(
        default_factory=list, description="Repeatable merchant id filter."
    ),
) -> FilterParams:
    if len(merchant_id) > 50 or any(len(m) > 40 for m in merchant_id):
        raise HTTPException(422, "Too many or too long `merchant_id` values.")
    return replace(base, merchant_id=merchant_id)
