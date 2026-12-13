"""The agent must not send model-written numbers (times, prices, phone numbers) that the
property documents, the guest or the agent configuration never mentioned."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.api.config import settings
from services.agent_runtime import engine as engine_mod
from services.agent_runtime.engine import AgentRuntimeEngine, _unsupported_numbers

POOL_CONTEXT = (
    '[Citation 1: Facilities Guide]\n<retrieved_document index="1">\n'
    "The swimming pool is open from 06:00 to 22:00. Day passes cost INR 1,500.\n"
    "</retrieved_document>"
)


def test_numbers_present_in_evidence_are_supported():
    assert _unsupported_numbers("The pool opens at 6 AM and closes at 10 PM.", [POOL_CONTEXT]) == []
    assert _unsupported_numbers("A day pass is ₹1500.", [POOL_CONTEXT]) == []
    assert _unsupported_numbers("Hello! How can I help you today?", [POOL_CONTEXT]) == []


def test_invented_numbers_are_flagged():
    assert _unsupported_numbers("The pool closes at 11 PM.", [POOL_CONTEXT]) == [11]
    assert _unsupported_numbers("Call us on 98765 43210.", [POOL_CONTEXT]) == [43210, 98765]


def test_guest_supplied_numbers_count_as_evidence():
    assert _unsupported_numbers("Sure, a table for 4 guests.", [POOL_CONTEXT, "Table for 4 please"]) == []


def _llm_answer(text):
    mod_ok = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"safe": true}'))])
    answer = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=None, content=text))])
    return [mod_ok, answer]


async def _turn(answer_text, context=POOL_CONTEXT):
    eng = AgentRuntimeEngine()
    with patch.object(engine_mod, "litellm") as mock_litellm, \
         patch.object(settings, "OPENAI_API_KEY", "sk-live-real-openai-key"), \
         patch.object(eng.rag_pipeline, "retrieve_context", AsyncMock(return_value=context)):
        mock_litellm.acompletion = AsyncMock(side_effect=_llm_answer(answer_text))
        mock_litellm.completion_cost = MagicMock(side_effect=Exception("no pricing"))
        return await eng.execute_agent_turn(
            agent_config={"model_name": "gpt-4o-mini"},
            user_message="When does the pool close?",
            organization_id="org_grounding",
            property_id="prop_grounding",
            agent_id="agt_grounding",
        )


@pytest.mark.asyncio
async def test_grounded_answer_is_sent_unchanged():
    res = await _turn("The pool is open until 10 PM.")
    assert res["response"] == "The pool is open until 10 PM."
    assert res["debug_trace"]["guardrail_triggered"] is None


@pytest.mark.asyncio
async def test_invented_time_is_replaced_with_document_excerpt():
    res = await _turn("The pool closes at 11 PM.")
    assert "11 PM" not in res["response"]
    assert "06:00 to 22:00" in res["response"]
    assert res["debug_trace"]["guardrail_triggered"] == "UNGROUNDED_ANSWER_REPLACED"
    assert res["debug_trace"]["ungrounded_numbers"] == [11]


@pytest.mark.asyncio
async def test_invented_number_without_documents_falls_back_to_front_desk():
    res = await _turn("Our spa is open 9 AM to 9 PM.", context="No specific property document context found.")
    assert "9 AM" not in res["response"]
    assert "front desk" in res["response"]
