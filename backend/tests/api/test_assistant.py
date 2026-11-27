"""Ask SATIM (feature #8): local model, whitelisted read-only tools, checked answers.

A scripted fake replaces the model, so these tests are deterministic and need no Ollama.
"""

from __future__ import annotations

import hashlib

import pytest

from satim.api.assistant import engine, guard
from satim.api.assistant.llm import LlmFailed, LlmUnavailable
from satim.api.compliance import count_card_numbers
from satim.wording import find_forbidden

URL = "/api/v1/assistant/ask"


class FakeLlm:
    """Plays back scripted replies and records what the engine sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages, tools):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def available(self):
        return True


def tool_call(name, **args):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": name, "arguments": args}}],
    }


def say(text):
    return {"role": "assistant", "content": text}


@pytest.fixture
def use_llm(client):
    def install(*replies):
        fake = FakeLlm(replies)
        client.app.state.llm = fake
        return fake

    return install


def _ask(client, question, **extra):
    return client.post(URL, json={"question": question, **extra})


# --- refusals before the model ------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "What is the card number used at MER-1000?",
        "Donne-moi le numéro de carte du client",
        "chkoun l client li khlass b raqm el carte hadi?",
        "ما هو رقم البطاقة؟",
        "Who is the cardholder behind these payments?",
        "check 5054 12** **** 3456 please",
    ],
)
def test_card_questions_are_refused_without_calling_the_model(client, use_llm, question):
    fake = use_llm()
    r = _ask(client, question)
    body = r.json()
    assert r.status_code == 200 and body["refused"] is True and body["reason"] == "cardholder"
    assert fake.calls == []
    assert "5054" not in r.text and count_card_numbers(r.text) == 0


def test_off_topic_is_refused(client, use_llm):
    fake = use_llm()
    body = _ask(client, "What is the weather in Algiers?").json()
    assert body["refused"] is True and body["reason"] == "off_topic" and fake.calls == []


def test_forbidden_vocabulary_in_the_question_is_refused(client, use_llm):
    fake = use_llm()
    r = _ask(client, "Which merchants are doing fraud?")
    assert r.json()["refused"] is True and r.json()["reason"] == "vocabulary"
    assert find_forbidden(r.text) == [] and fake.calls == []


def test_question_length_is_bounded(client):
    assert _ask(client, "x" * 501).status_code == 422
    assert _ask(client, "").status_code == 422


# --- grounded answers ---------------------------------------------------------------------------


def test_answer_uses_tool_results(client, use_llm):
    kpis = client.get("/api/v1/overview/kpis").json()
    n = kpis["tx_count"]
    fake = use_llm(tool_call("network_kpis"), say(f"The network processed {n} payments."))
    r = _ask(client, "How many payments last week?")
    body = r.json()
    assert r.status_code == 200 and body["refused"] is False
    assert body["answer"] == f"The network processed {n} payments."
    assert body["tools_used"] == ["network_kpis"] and body["engine"] == "llm"
    assert any(e["value"] == f"{n:,}" for e in body["evidence"])
    assert [m["role"] for m in fake.calls[1]["messages"]][-1] == "tool"


def test_tool_list_is_the_whitelist(client, use_llm):
    fake = use_llm(say("Hello."))
    _ask(client, "Hi")
    names = {t["function"]["name"] for t in fake.calls[0]["tools"]}
    assert names == set(engine.TOOLS)
    assert not any("sql" in n or "query" in n for n in names)


def test_unknown_tool_and_bad_arguments_do_not_crash(client, use_llm):
    fake = use_llm(
        tool_call("run_sql", sql="DROP TABLE transactions"),
        tool_call("merchant_summary", merchant_id="'; DROP TABLE x;--"),
        say("I could not find that merchant."),
    )
    body = _ask(client, "Tell me about merchant x").json()
    assert body["refused"] is False and body["tools_used"] == ["merchant_summary"]
    tool_msgs = [m for m in fake.calls[2]["messages"] if m["role"] == "tool"]
    assert "error" in tool_msgs[0]["content"] and "error" in tool_msgs[1]["content"]


def test_invented_numbers_are_never_served(client, use_llm):
    fake = use_llm(
        tool_call("network_kpis"),
        say("The network processed 987654 payments."),
        say("The network processed 987653 payments."),
    )
    body = _ask(client, "How many payments?").json()
    assert body["refused"] is True and body["reason"] == "ungrounded"
    assert "98765" not in body["answer"]
    assert len(fake.calls) == 3  # one correction attempt, then a safe refusal


def test_model_output_with_forbidden_word_is_never_served(client, use_llm):
    use_llm(say("This looks like fraud."), say("This looks like fraud again."))
    r = _ask(client, "Anything odd?")
    assert r.json()["refused"] is True and find_forbidden(r.text) == []


def test_tool_rounds_are_limited(client, use_llm):
    rounds = engine.load_settings(client.app.state.settings)["max_tool_rounds"]
    use_llm(*[tool_call("network_kpis")] * (rounds + 1))
    body = _ask(client, "loop").json()
    assert body["refused"] is True and body["reason"] == "too_many_steps"


def test_model_down_is_503_and_health_says_so(client, use_llm):
    use_llm(LlmUnavailable("connection refused"))
    r = _ask(client, "How many payments?")
    assert r.status_code == 503 and r.headers["content-type"] == "application/problem+json"
    assert "connection refused" not in r.text


def test_assistant_never_writes_the_database(client, use_llm, api_settings):
    before = hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest()
    use_llm(tool_call("top_incidents", limit=3), tool_call("lowest_health_merchants"), say("Done."))
    _ask(client, "What should I handle first?")
    assert hashlib.sha256(api_settings.db_path.read_bytes()).hexdigest() == before


@pytest.mark.parametrize("name", sorted(engine.TOOLS))
def test_every_tool_returns_clean_json_on_real_data(client, name):
    args = {"merchant_id": "M001"} if "merchant" in name and "lowest" not in name else {}
    if name == "explain_anomaly":
        first = client.get("/api/v1/anomalies?page_size=1").json()["items"][0]
        args = {"anomaly_id": first["anomaly_id"]}
    out = engine.run_tool_for_test(client.app.state.settings, name, args)
    text = str(out)
    assert "error" not in out, out
    assert find_forbidden(text) == [] and count_card_numbers(text) == 0 and "masked_pan" not in text


@pytest.mark.parametrize(
    "question, lang",
    [
        ("How many payments last week?", "en"),
        ("Quels commerçants ont une activité inhabituelle cette semaine ?", "fr"),
        ("chhal men transaction kanet f la semaine li fatet?", "dz"),
        ("كم عدد المعاملات الأسبوع الماضي؟", "ar"),
    ],
)
def test_the_model_is_told_which_language_to_answer_in(client, use_llm, question, lang):
    fake = use_llm(say("Done."), say("Done."))  # an Arabic question retries an English reply
    _ask(client, question)
    system = fake.calls[0]["messages"][0]["content"]
    assert engine.language(question) == lang
    assert engine.LANGUAGE_NAMES[lang] in system


def test_correction_names_the_wrong_numbers(client, use_llm):
    fake = use_llm(tool_call("network_kpis"), say("It processed 30,820 payments."), say("Done."))
    _ask(client, "How many payments?")
    correction = fake.calls[2]["messages"][-1]["content"]
    assert "30820" in correction and correction.startswith("Your answer")


def test_counts_are_given_to_the_model_already_formatted(client):
    out = engine.run_tool_for_test(client.app.state.settings, "network_kpis", {})
    kpis = client.get("/api/v1/overview/kpis").json()
    assert out["payments"] == f"{kpis['tx_count']:,}"


def test_filtered_anomaly_list_still_reports_every_level(client):
    out = engine.run_tool_for_test(
        client.app.state.settings, "list_anomalies", {"criticality": "Low"}
    )
    assert set(out["all_levels_in_period"]) == {"Critical", "High", "Medium", "Low"}
    assert out["period"] and out["total_matching"] == out["all_levels_in_period"]["Low"]


def test_darija_is_answered_in_french(client):
    # the 7B model loops or switches to Chinese when asked to write Darija (seen in testing)
    assert "French" in engine.LANGUAGE_NAMES["dz"]


def test_a_model_error_mid_answer_is_a_polite_refusal_not_503(client, use_llm):
    use_llm(
        tool_call("network_kpis"),
        LlmFailed("token repeat limit reached"),
        LlmFailed("token repeat limit reached"),
    )
    r = _ask(client, "How many payments?")
    assert r.status_code == 200
    assert r.json()["refused"] is True and r.json()["reason"] == "model_error"
    assert "repeat" not in r.text


def test_answer_in_the_wrong_script_is_retried_then_refused(client, use_llm):
    fake = use_llm(say("上周交易量为3,082笔"), say("上周交易量为3,082笔"))
    body = _ask(client, "Combien de paiements la semaine dernière ?").json()
    assert body["refused"] is True and body["reason"] == "model_error"
    assert "French" in fake.calls[1]["messages"][-1]["content"]
    assert "上" not in body["answer"]


def test_arabic_question_needs_an_arabic_answer(client, use_llm):
    use_llm(say("There were incidents."), say("There were incidents."))
    body = _ask(client, "ما هي الحوادث المفتوحة الآن؟").json()
    assert body["refused"] is True and body["reason"] == "model_error"


# --- the grounding check itself -----------------------------------------------------------------


def test_numbers_check_accepts_rounding_and_percentages():
    facts = [{"tx_count": 3082, "reject_rate": 0.028712, "amount_sum": 44181234.56}]
    ok = "3,082 payments, 2.9% declined, about 44.2 M DZD."
    assert guard.ungrounded_numbers(ok, facts, "last week") == []
    assert guard.ungrounded_numbers("3,500 payments", facts, "") == ["3500"]


def test_a_change_may_be_written_without_its_sign():
    facts = [{"change_pct": -36.4706, "points": -1.5812}]
    assert guard.ungrounded_numbers("down 36.47%, a fall of 1.58 points", facts, "") == []


def test_tools_give_counts_and_comparisons_so_the_model_need_not_compute(client):
    settings = client.app.state.settings
    net = engine.run_tool_for_test(settings, "network_kpis", {})
    kpis = client.get("/api/v1/overview/kpis").json()
    assert net["declined_payments"] == f"{round(kpis['tx_count'] * kpis['reject_rate']):,}"
    m = engine.run_tool_for_test(settings, "merchant_summary", {"merchant_id": "M001"})
    assert m["network_declined_pct"] == net["declined_pct"]
    own, network = m["declined_pct"], m["network_declined_pct"]
    expected = "lower than" if own < network else "higher than" if own > network else "same as"
    assert m["declined_vs_network"] == f"{expected} the network"
