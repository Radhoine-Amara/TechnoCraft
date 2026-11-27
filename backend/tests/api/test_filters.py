from datetime import date

from satim.api.filters import FilterParams

INJECTION = "x' OR 1=1; DROP TABLE transactions; --"


def test_where_is_parameterised():
    f = FilterParams(
        date_from=date(2026, 11, 1),
        date_to=date(2026, 11, 7),
        merchant_id=["M1", INJECTION],
        category=INJECTION,
        channel="pos",
        status="declined",
    )
    sql, params = f.where("t", has_channel=True)
    assert INJECTION not in sql and "DROP" not in sql
    assert sql.count("?") == len(params) and INJECTION in params
    assert "t.channel" in sql and "t.status" in sql


def test_where_skips_transaction_only_fields_on_merchant_day_tables():
    f = FilterParams(channel="pos", status="declined", category="Food & Dining")
    sql, params = f.where("d", has_channel=False)
    assert "channel" not in sql and "status" not in sql and params == ["Food & Dining"]


def test_empty_filter_is_true():
    sql, params = FilterParams().where("t", has_channel=True)
    assert sql == "TRUE" and params == []
