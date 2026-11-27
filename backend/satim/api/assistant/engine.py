"""Ask SATIM: question -> guard -> model with whitelisted tools -> checked answer (feature #8)."""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from typing import Any, Protocol

import duckdb

from satim.api.assistant import guard, periods
from satim.api.assistant.llm import LlmFailed
from satim.api.assistant.tools import TOOLS, Context, run_tool
from satim.api.repositories import meta
from satim.config import Settings, load_config

log = logging.getLogger("satim.api.assistant")

__all__ = ["TOOLS", "ask", "load_settings", "run_tool_for_test"]

REFUSALS = {
    "model_error": {
        "en": "The assistant could not finish this answer. Please rephrase the question or try "
        "again.",
        "fr": "L'assistant n'a pas pu terminer cette réponse. Reformulez la question ou réessayez.",
    },
    "cardholder": {
        "en": "I can't help with individual cards or cardholders. I only analyse merchant-level "
        "payment activity. Try asking about a merchant, a channel or an incident.",
        "fr": "Je ne peux pas répondre sur une carte ou un porteur en particulier. J'analyse "
        "uniquement l'activité des commerçants. Posez une question sur un commerçant, un canal "
        "ou un incident.",
    },
    "off_topic": {
        "en": "That is outside what I can help with. I answer questions about payment volumes, "
        "decline rates, incidents and merchant health.",
        "fr": "Cette question sort de mon domaine. Je réponds sur les volumes de paiement, les "
        "refus, les incidents et la santé des commerçants.",
    },
    "vocabulary": {
        "en": "I describe unusual activity and incidents, not intent. Please rephrase, for "
        "example: 'Which merchants show unusual activity this week?'",
        "fr": "Je décris des activités inhabituelles et des incidents, pas des intentions. "
        "Reformulez, par exemple : « Quels commerçants ont une activité inhabituelle cette "
        "semaine ? »",
    },
    "ungrounded": {
        "en": "I could not produce an answer backed by the data. Please try a more specific "
        "question, or check the dashboard pages linked below.",
        "fr": "Je n'ai pas pu produire une réponse fondée sur les données. Essayez une question "
        "plus précise, ou consultez les pages liées ci-dessous.",
    },
    "too_many_steps": {
        "en": "That question needs too many steps. Please split it into smaller questions.",
        "fr": "Cette question demande trop d'étapes. Découpez-la en questions plus simples.",
    },
}

SYSTEM_PROMPT = """You are Ask SATIM, an assistant for SATIM payment operations analysts.
You answer questions about merchant-level payment activity in Algeria: payment volumes, decline
rates, unusual activity, incidents, merchant health scores and the 7-day outlook.

Rules:
1. Always use the tools to get data. Every number in your answer must appear in a tool result.
   Never estimate, compute new figures or invent numbers. Quote numbers as the tools give them.
2. Only talk about merchants, channels, categories and the network. Never about individual cards,
   cardholders or customers.
3. Use neutral words: "unusual activity", "incident", "declined payments". Do not speculate about
   anyone's intent.
4. Reply in {language_name}.
5. Be brief: at most 3 short sentences, or a list of at most 5 short items. Mention the
   period the figures cover. Do not repeat the question or add a closing remark.
6. If the tools cannot answer, say so plainly.
7. Do not add conclusions the tool results do not state. For example, never say everything is
   normal unless a tool result says so.
8. You can only read data. You cannot change, delete or export anything.

Which tool to use (examples):
- "How many payments yesterday?" / "Combien de paiements hier ?" -> network_kpis with the dates
- "What is the network decline rate?" / "Quel est le taux de refus du réseau ?" -> network_kpis
- "How many payments through POS terminals?" -> network_kpis with channel "pos" (check `scope`)
- "Which category / channel had the most payments?" -> breakdown, then `largest_by_payments`
  (never answer "most" or "highest" from network_kpis: it covers one scope only)
- "Decline rate for each channel?" / "Taux de refus par catégorie ?" -> breakdown (by channel or
  category). Use `largest_by_payments` and `highest_decline_rate` as given.
- "What should I handle first?" / "Quels incidents sont ouverts ?" -> top_incidents; name the
  incident, its merchants, the owner team and the first action
- "Which merchants are in bad shape?" / "Quels commerçants vont mal ?" -> lowest_health_merchants
- "How is MER-1000 doing?" / "Comment va MER-1000 ?" -> merchant_summary; give its payments,
  declined share and health score
- "Unusual activity this week?" / "Activité inhabituelle ?" -> list_anomalies
- "How many critical days?" / "Combien de jours critiques ?" -> list_anomalies; use
  `all_levels_in_period`
- "Why was MER-1000 flagged on 2026-11-02?" -> explain_anomaly with anomaly_id "MER-1000-2026-11-02"
- "What do you expect next week?" / "Prévisions pour MER-1000 ?" -> merchant_forecast; give
  `expected_total_payments` and the busiest day

The data ends on {last_day}. Without dates the tools cover the 7 days ending {last_day}.
Merchant ids look like MER-1000.{period_hint}"""

PERIOD_HINT = (
    "\n\nThe question refers to {label}: from {start} to {end}. Pass date_from={start} and "
    "date_to={end} to every tool that accepts dates."
)


class Llm(Protocol):
    def chat(self, messages: list[dict], tools: list[dict]) -> dict[str, Any]: ...

    def available(self) -> bool: ...


def load_settings(settings: Settings) -> dict:
    return load_config("assistant", settings)


LANGUAGE_NAMES = {"en": "English", "fr": "French"}
# Answers must be in Latin script: other scripts are the model's fallback languages.
_FOREIGN_SCRIPT = re.compile(
    "["
    + chr(0x0400) + "-" + chr(0x04FF)  # Cyrillic
    + chr(0x0600) + "-" + chr(0x06FF)  # Arabic
    + chr(0x3040) + "-" + chr(0x30FF)  # Japanese
    + chr(0x3400) + "-" + chr(0x9FFF)  # Chinese
    + chr(0xAC00) + "-" + chr(0xD7AF)  # Korean
    + "]"
)  # fmt: skip
_FRENCH = re.compile(
    r"\b(quels?|quelles?|combien|commer[cç]ants?|semaine|est-ce|pourquoi|comment|le|la|les|des|"
    r"du|hier|depuis|refus|il|est|sont|ont|paiements?|taux|avec|pour|dans|une|aux|selon)\b"
)


def script_ok(answer: str, lang: str) -> bool:
    """The answer is written in Latin script (English or French)."""
    return not _FOREIGN_SCRIPT.search(answer)


def language(text: str) -> str:
    """``fr`` or ``en`` (the default). Answers are given in English or French only."""
    folded = guard.fold(text)
    if _FRENCH.search(folded) or re.search(r"[éèêàçù]", text.lower()):
        return "fr"
    return "en"


def correction(problem: str, bad_numbers: list[str]) -> str:
    """Tell the model exactly what to fix (a vague request did not help it)."""
    if problem == "ungrounded" and bad_numbers:
        return (
            "Your answer used numbers that are not in the tool results: "
            + ", ".join(bad_numbers)
            + ". Answer again and copy every number exactly as the tools wrote it "
            "(for example 3,082 or 2.9)."
        )
    return (
        "Your answer used wording or content that is not allowed. Answer again using only the "
        "tool results, in neutral wording, without card or customer details."
    )


def _refused(reason: str, lang: str, model: str, tools_used=(), evidence=()) -> dict:
    return {
        "answer": REFUSALS[reason][lang],
        "refused": True,
        "reason": reason,
        "evidence": list(evidence),
        "tools_used": list(tools_used),
        "engine": "llm",
        "model": model,
    }


def _arguments(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return None
    return raw if raw is not None else {}


def ask(
    question: str,
    lang: str,
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    llm: Llm,
) -> dict:
    cfg = load_settings(settings)
    lang = language(question) if lang == "auto" else lang
    model = cfg["model"]
    reason = guard.refusal_reason(question, cfg["refuse"])
    if reason:
        return _refused(reason, lang, model)

    first_day, last_day = meta.date_range(con)
    last_day = last_day or date.today()
    period = periods.resolve(question, last_day, first_day or last_day, meta.test_start(con))
    hint = (
        PERIOD_HINT.format(label=period.label, start=period.start, end=period.end) if period else ""
    )
    ctx = Context(con, settings, int(cfg["max_rows_per_tool"]))
    specs = [spec for spec, _ in TOOLS.values()]
    messages: list[dict] = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT.format(
                last_day=last_day, language_name=LANGUAGE_NAMES[lang], period_hint=hint
            ),
        },
        {"role": "user", "content": question},
    ]
    facts: list[dict] = []
    evidence: list[dict] = []
    tools_used: list[str] = []
    rounds = retries = 0
    max_retries = int(cfg["retries_on_ungrounded"])
    while True:
        try:
            reply = llm.chat(messages, specs)
        except LlmFailed:  # server up, generation failed: try once more, then refuse politely
            log.warning("assistant generation failed", exc_info=True)
            if retries < max_retries:
                retries += 1
                continue
            return _refused("model_error", lang, model, tools_used, evidence)
        calls = reply.get("tool_calls") or []
        if calls:
            rounds += 1
            if rounds > int(cfg["max_tool_rounds"]):
                return _refused("too_many_steps", lang, model, tools_used, evidence)
            messages.append(
                {"role": "assistant", "content": reply.get("content") or "", "tool_calls": calls}
            )
            for call in calls:
                fn = call.get("function", {})
                name = str(fn.get("name", ""))
                result = run_tool(ctx, name, _arguments(fn.get("arguments")))
                if name in TOOLS and name not in tools_used:
                    tools_used.append(name)
                for item in result.pop("_evidence", []):
                    if item not in evidence:
                        evidence.append(item)
                facts.append(result)
                messages.append(
                    {"role": "tool", "tool_name": name, "content": json.dumps(result, default=str)}
                )
            continue

        answer = (reply.get("content") or "").strip()
        if script_ok(answer, lang):
            problem = guard.answer_problem(answer, facts, question)
        else:
            problem = "model_error"  # wrong language (e.g. Chinese): retried, never served
        if problem is None:
            return {
                "answer": answer,
                "refused": False,
                "reason": None,
                "evidence": evidence,
                "tools_used": tools_used,
                "engine": "llm",
                "model": model,
            }
        log.info("assistant answer rejected: %s", problem)  # the text itself is not logged
        if retries < max_retries:
            retries += 1
            fix = (
                f"Reply again, only in {LANGUAGE_NAMES[lang]}, using the tool results."
                if problem == "model_error"
                else correction(problem, guard.ungrounded_numbers(answer, facts, question))
            )
            messages += [
                {"role": "assistant", "content": answer},
                {"role": "user", "content": fix},
            ]
            continue
        return _refused(problem, lang, model, tools_used, evidence)


def run_tool_for_test(settings: Settings, name: str, args: dict) -> dict:
    """Run one tool on its own connection (used by tests and the smoke check)."""
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        cfg = load_settings(settings)
        return run_tool(Context(con, settings, int(cfg["max_rows_per_tool"])), name, args)
    finally:
        con.close()
