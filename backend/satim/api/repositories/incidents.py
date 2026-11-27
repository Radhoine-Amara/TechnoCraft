"""Incidents computed on read from the stored flags (DL-010).

Every input query is limited to days up to ``as_of``. With ``as_of=None`` (all data), replay and
the live view are the same function on different inputs.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date

import duckdb

from satim.api.calendar import SEVERITY_ORDER, Explainer
from satim.api.filters import FilterParams
from satim.pipeline.incidents import DayState, MemberDay, build_incidents

# Cumulative channel counts up to each flagged day -> the merchant's dominant channel so far.
# The ticket falls back to the day's median, then to the category median of earlier days.
_MEMBERS = """
WITH cum AS (
    SELECT merchant_id, day,
           sum(ch_pos) OVER w AS pos, sum(ch_ecommerce) OVER w AS ecommerce,
           sum(ch_mobile) OVER w AS mobile, sum(ch_contactless) OVER w AS contactless,
           sum(ch_transfer) OVER w AS transfer
    FROM merchant_daily WHERE CAST(day AS DATE) <= ?
    WINDOW w AS (PARTITION BY merchant_id ORDER BY day ROWS UNBOUNDED PRECEDING)
)
SELECT e.merchant_id, CAST(e.day AS DATE) AS day, d.category,
       c.pos, c.ecommerce, c.mobile, c.contactless, c.transfer,
       e.signal_type, e.signal_label, e.criticality, e.anomaly_score, s.confidence,
       d.n_tx, d.lambda_adjusted, d.n_declined, d.r0_decline, d.n_reversal, d.r0_reversal,
       coalesce(
           d.amt_ref_median, d.amt_median,
           (SELECT median(d2.amt_median) FROM merchant_daily d2
            WHERE d2.category = d.category AND d2.day < d.day)
       ) AS ticket
FROM anomaly_explanations e
JOIN merchant_daily d ON d.merchant_id = e.merchant_id AND d.day = e.day
JOIN cum c ON c.merchant_id = e.merchant_id AND c.day = e.day
JOIN anomaly_scores s ON s.merchant_id = e.merchant_id AND s.day = e.day
WHERE CAST(e.day AS DATE) <= ?
"""
_CHANNELS = ("pos", "ecommerce", "mobile", "contactless", "transfer")


def _num(v):
    return None if v is None else float(v)


def _dominant(counts: dict[str, float | None]) -> str | None:
    best = max(_CHANNELS, key=lambda ch: (counts[ch] or 0, -_CHANNELS.index(ch)))
    return best if counts[best] else None


def _inputs(con: duckdb.DuckDBPyConnection, as_of: date | None):
    (last,) = con.execute(
        "SELECT max(CAST(day AS DATE)) FROM merchant_daily WHERE CAST(day AS DATE) <= ?",
        [as_of or date.max],
    ).fetchone()
    if last is None:
        return [], {}, None
    cur = con.execute(_MEMBERS, [last, last])
    cols = [d[0] for d in cur.description]
    members = []
    for row in cur.fetchall():
        r = dict(zip(cols, row, strict=True))
        members.append(
            MemberDay(
                merchant_id=r["merchant_id"],
                day=r["day"],
                category=r["category"],
                channel=_dominant({ch: r[ch] for ch in _CHANNELS}),
                signal_type=r["signal_type"],
                signal_label=r["signal_label"],
                criticality=r["criticality"],
                anomaly_score=float(r["anomaly_score"]),
                confidence=float(r["confidence"]),
                n_tx=int(r["n_tx"]),
                lambda_adjusted=_num(r["lambda_adjusted"]),
                n_declined=int(r["n_declined"]),
                r0_decline=_num(r["r0_decline"]),
                n_reversal=int(r["n_reversal"]),
                r0_reversal=_num(r["r0_reversal"]),
                ticket=_num(r["ticket"]),
            )
        )
    days = {
        (mid, day): DayState(int(n), _num(lam), bool(flag))
        for mid, day, n, lam, flag in con.execute(
            "SELECT merchant_id, CAST(day AS DATE), n_tx, lambda_adjusted, is_anomaly "
            "FROM merchant_daily WHERE CAST(day AS DATE) <= ?",
            [last],
        ).fetchall()
    }
    return members, days, last


def queue(
    con: duckdb.DuckDBPyConnection,
    cfg: dict,
    actions: dict,
    as_of: date | None = None,
    channel_labels: dict[str, str] | None = None,
    explainer: Explainer | None = None,
) -> list[dict]:
    """The full ranked queue (ranks 1..N) as of a date. Calendar entries lower the criticality of
    the members they explain before ranking, so an explained incident ranks lower."""
    members, days, last = _inputs(con, as_of)
    if last is None:
        return []
    explained: dict[tuple[str, date], dict] = {}
    if explainer is not None:
        shown = []
        for m in members:
            item = explainer.apply(
                {
                    "merchant_id": m.merchant_id,
                    "category": m.category,
                    "day": m.day,
                    "signal_type": m.signal_type,
                    "criticality": m.criticality,
                }
            )
            explained[(m.merchant_id, m.day)] = item
            shown.append(replace(m, criticality=item["criticality"]))
        members = shown
    out = build_incidents(members, days, last, cfg, actions, channel_labels)
    for inc in out:
        notes = [explained.get((x["merchant_id"], x["day"])) for x in inc["members"]]
        notes = [n for n in notes if n and n["explained_by"]]
        events = {e["event_id"]: e for n in notes for e in n["explained_by"]}
        inc["explained_by"] = list(events.values())
        originals = [n["original_criticality"] for n in notes]
        top = min(
            [*originals, *(x["criticality"] for x in inc["members"])], key=SEVERITY_ORDER.index
        )
        inc["original_criticality"] = top if events and top != inc["criticality"] else None
        inc["n_member_days"] = len(inc["members"])
        inc["categories"] = sorted({m["category"] for m in inc["members"] if m["category"]})
    return out


def select(
    incidents: list[dict],
    f: FilterParams,
    status: str | None,
    criticality: str | None,
    group_by: str | None,
) -> list[dict]:
    """Filter the queue without re-ranking: an item keeps its queue rank."""

    def keep(i: dict) -> bool:
        return (
            (f.date_from is None or i["end_day"] >= f.date_from)
            and (f.date_to is None or i["start_day"] <= f.date_to)
            and (not f.merchant_id or bool(set(f.merchant_id) & set(i["merchants"])))
            and (f.category is None or f.category in i["categories"])
            and (status is None or i["status"] == status)
            and (criticality is None or i["criticality"] == criticality)
            and (group_by is None or i["group_by"] == group_by)
        )

    return [i for i in incidents if keep(i)]


def timeline(incident: dict) -> list[dict]:
    """Per flagged day: merchants affected, observed vs expected transactions."""
    by_day: dict[date, list[dict]] = defaultdict(list)
    for m in incident["members"]:
        by_day[m["day"]].append(m)
    return [
        {
            "day": day,
            "n_merchants": len(ms),
            "observed_tx": sum(m["observed_tx"] for m in ms),
            "expected_tx": sum(m["expected_tx"] or 0 for m in ms),
        }
        for day, ms in sorted(by_day.items())
    ]
