from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Request

from satim.api.assistant import engine
from satim.api.assistant.llm import LlmUnavailable
from satim.api.deps import get_app_settings, get_db
from satim.api.schemas import AssistantAnswer, AssistantQuestion
from satim.config import Settings

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post(
    "/ask",
    response_model=AssistantAnswer,
    summary="Ask SATIM: questions about merchant activity, answered from the data",
    description="Runs a local model (Ollama) that can only call read-only tools. Card and "
    "cardholder questions are refused before the model runs; every answer is checked for "
    "numbers not found in the tool results, card data and forbidden wording. 503 when the "
    "model is not running.",
    responses={503: {"description": "The local model is not available."}},
)
def ask(
    body: AssistantQuestion,
    request: Request,
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AssistantAnswer:
    try:
        out = engine.ask(body.question, body.lang, con, settings, request.app.state.llm)
    except LlmUnavailable:
        raise HTTPException(
            503, "The assistant's local model is not running. Start Ollama and try again."
        ) from None
    return AssistantAnswer.model_validate(out)
