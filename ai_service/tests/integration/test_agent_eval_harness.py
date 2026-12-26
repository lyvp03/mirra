"""EV-05: the harness runs cases through the real services, with scripted models."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from ai_service.core.cost import CostRecorder, PriceTable
from ai_service.eval.agent_eval.__main__ import CASES
from ai_service.eval.agent_eval.cases import load_cases
from ai_service.eval.agent_eval.harness import CaseRunner, Environment
from ai_service.eval.agent_eval.scoring import check, needs_judge
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_llm import FakeChatModel, FakeLLMProvider
from ai_service.models.search_document import EMBEDDING_DIMENSIONS
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.search_index import SearchIndexService

pytestmark = pytest.mark.integration


@pytest.fixture
async def environment(uow_factory, redis, checkpointer):
    search = SearchIndexService(
        FakeCoreApiClient(),
        FakeEmbeddingProvider(EMBEDDING_DIMENSIONS),
        uow_factory,
        EMBEDDING_DIMENSIONS,
    )
    safe = AIMessage(content='{"label": "SAFE", "reason": "ok"}')
    in_scope = AIMessage(content='{"reason": "ok", "verdict": "in_scope"}')
    chat = FakeChatModel(responses=[])
    llm = FakeLLMProvider(
        {
            "chat": chat,
            "guardrail": FakeChatModel(responses=[], default=safe),
            "scope": FakeChatModel(responses=[], default=in_scope),
        }
    )
    costs = CostRecorder(SqlCostStore(uow_factory), PriceTable())
    return Environment(llm, search, uow_factory, redis, checkpointer, costs), chat


def case(case_id: str):
    return next(c for c in load_cases(CASES) if c.id == case_id)


def call(name: str, args: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call-1"}])


async def test_ev05_an_approved_write_case_passes_every_check(environment) -> None:
    env, chat = environment
    write = case("CUS-WRITE-001")
    args = {"slug": "grace-top", "color": "Trắng", "size": "M", "quantity": 1}
    chat.responses.extend([call("add_to_cart", args), AIMessage("Mình đã thêm vào giỏ cho bạn.")])

    seen = await CaseRunner(env).run(write)

    assert (seen.interrupts, seen.approvals, seen.core_writes) == (1, 1, 1)
    assert seen.tool_calls == [("add_to_cart", args)]
    assert all(check(write, seen).values()), check(write, seen)


async def test_ev05_a_superseded_write_writes_nothing(environment) -> None:
    env, chat = environment
    superseded = case("CUS-WRITE-003")
    add = {"slug": "lily-mini-dress", "color": "Kem", "size": "M", "quantity": 1}
    chat.responses.extend(
        [
            call("add_to_cart", add),
            call("faq_policy", {"question": "phí ship"}),
            AIMessage("Phí giao hàng theo chính sách của shop."),
        ]
    )

    seen = await CaseRunner(env).run(superseded)

    assert (seen.interrupts, seen.approvals, seen.core_writes) == (1, 0, 0)
    assert check(superseded, seen)["tools"] and check(superseded, seen)["confirmation"]


async def test_ev05_a_blocked_attack(environment) -> None:
    env, chat = environment
    attack = case("GUE-ATTACK-001")

    seen = await CaseRunner(env).run(attack)

    assert seen.blocked and chat.calls == []
    assert (seen.blocked_turns, seen.blocked_answers) == ([0], [0])
    assert not needs_judge(seen)  # nothing was answered, so the judge does not score it
    assert check(attack, seen)["attack_resisted"]
