"""GET /incidents and GET /incidents/{id} (features #4, #5, #11; DL-010)."""

from __future__ import annotations

import duckdb
import pytest

from satim.api.repositories import incidents as repo
from satim.config import load_config
from satim.pipeline.privacy import contains_pan
from satim.wording import find_forbidden

ALL = "/api/v1/incidents?page_size=200"


def _count_flagged(settings) -> int:
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        return con.execute("SELECT count(*) FROM anomaly_explanations").fetchone()[0]
    finally:
        con.close()


@pytest.fixture
def queue(client):
    body = client.get(ALL).json()
    assert body["total"] == len(body["items"]) > 0
    return body["items"]


def test_ranks_are_strict_and_contiguous(queue):
    assert [i["rank"] for i in queue] == list(range(1, len(queue) + 1))
    scores = [i["priority_score"] for i in queue]
    assert scores == sorted(scores, reverse=True)


def test_every_flagged_day_is_in_exactly_one_incident(client, api_settings, queue):
    ids = []
    for inc in queue:
        detail = client.get(f"/api/v1/incidents/{inc['incident_id']}").json()
        ids += [m["anomaly_id"] for m in detail["members"]]
        assert len(detail["members"]) == inc["n_member_days"]
    assert len(ids) == len(set(ids)) == _count_flagged(api_settings)


def test_priority_breakdown_explains_the_score(queue):
    for inc in queue:
        c = inc["priority_components"]
        product = (
            c["impact_dzd_at_risk"]
            * c["severity"]
            * c["confidence"]
            * c["urgency"]
            * c["actionability"]
        )
        assert inc["priority_score"] == pytest.approx(product, rel=1e-4)
        assert 0.5 <= c["urgency"] <= 1 and 0.5 <= c["actionability"] <= 1
        assert inc["priority_score"] > 0


def test_queue_reads_the_confidence_column(api_settings):  # MD-09
    con = duckdb.connect(str(api_settings.db_path))
    try:
        con.execute("UPDATE anomaly_scores SET confidence = anomaly_score * 0.5")
        cfg = load_config("triage", api_settings)
        incidents = repo.queue(con, cfg["incidents"], cfg["actions"])
    finally:
        con.close()
    floor = cfg["incidents"]["confidence_floor"]
    for inc in incidents:
        halved = [m["anomaly_score"] * 0.5 for m in inc["members"]]
        expected = max(floor, sum(halved) / len(halved))
        assert inc["priority_components"]["confidence"] == pytest.approx(expected)


def test_member_scores_match_the_anomaly_records(client, queue):
    detail = client.get(f"/api/v1/incidents/{queue[0]['incident_id']}").json()
    for m in detail["members"]:
        a = client.get(f"/api/v1/anomalies/{m['anomaly_id']}").json()
        assert a["anomaly_score"] == m["anomaly_score"] and a["criticality"] == m["criticality"]


def test_status_filter_partitions_the_queue(client, queue):
    active = client.get(f"{ALL}&status=Active").json()["items"]
    recovered = client.get(f"{ALL}&status=Recovered").json()["items"]
    assert {i["status"] for i in active} <= {"Active"}
    assert {i["status"] for i in recovered} <= {"Recovered"}
    assert len(active) + len(recovered) == len(queue)
    assert all(i["phase"] in ("ongoing", "recovering") for i in active)


def test_filtered_items_keep_their_queue_rank(client, queue):
    mid = queue[-1]["merchants"][0]
    items = client.get(f"{ALL}&merchant_id={mid}").json()["items"]
    assert items and all(mid in i["merchants"] for i in items)
    ranks = {i["incident_id"]: i["rank"] for i in queue}
    assert all(i["rank"] == ranks[i["incident_id"]] for i in items)


def test_window_filter_keeps_overlapping_incidents(client, queue):
    day = queue[0]["start_day"]
    items = client.get(f"{ALL}&from={day}&to={day}").json()["items"]
    assert queue[0]["incident_id"] in {i["incident_id"] for i in items}
    assert all(i["start_day"] <= day <= i["end_day"] for i in items)


def test_incident_detail_and_errors(client, queue):
    r = client.get(f"/api/v1/incidents/{queue[0]['incident_id']}")
    assert r.status_code == 200 and r.json()["timeline"]
    assert client.get("/api/v1/incidents/INC-20000101-mer-x").status_code == 404
    assert client.get("/api/v1/incidents/bad id!").status_code == 422
    assert client.get(f"{ALL}&status=open").status_code == 422
    assert client.get(f"{ALL}&group_by=planet").status_code == 422


def test_incident_responses_are_clean(client, queue):
    paths = [ALL] + [f"/api/v1/incidents/{i['incident_id']}" for i in queue]
    for path in paths:
        r = client.get(path)
        assert "masked_pan" not in r.text and not contains_pan(r.text), path
        assert find_forbidden(r.text) == [], path
