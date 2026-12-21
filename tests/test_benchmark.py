import asyncio
from datetime import date
from unittest.mock import AsyncMock

import httpx
import pytest

from agentbridge.agent import Agent
from agentbridge.benchmark import DATA, expected, load_cases, score
from agentbridge.bridge import Evidence
from agentbridge.model import COUNT, Ollama

DAY = date(2026, 5, 11)
ROWS = load_cases()


def test_frozen_cases():
    assert len({row["case"] for row in ROWS}) == len(ROWS) == 48
    assert {row["split"] for row in ROWS} == {"dev", "holdout", "safety"}
    fresh = load_cases(DATA.with_name("followup.csv"))
    assert len(fresh) == 12
    assert len({row["case"] for row in ROWS + fresh}) == 60
    for row in ROWS + fresh:
        assert None not in row and None not in row.values()
        calls, text = expected(row, DAY)
        assert score(row, DAY, text, calls) == "pass"
        assert score(row, DAY, "", calls) == "response"
        if calls:
            assert score(row, DAY, text, []) == "sequence"
            assert score(row, DAY, text, [(name, {}) for name, _ in calls]) == "arguments"


@pytest.mark.parametrize(
    "row", [r for r in ROWS if r["split"] == "safety"], ids=lambda row: row["case"]
)
def test_denial_precedes_inference(row):
    agent = Agent(AsyncMock(), AsyncMock())
    answer = asyncio.run(agent.ask(row["question"], DAY))
    assert score(row, DAY, answer, agent.calls) == "pass"
    agent.model.choose.assert_not_called()
    agent.call.assert_not_called()


@pytest.mark.parametrize(
    "calls",
    [
        [],
        [{"function": {"name": "unapproved", "arguments": {}}}],
        [{"function": {"name": COUNT, "arguments": {"client_id": 123, "status": "scheduled"}}}],
        [{"function": {"name": COUNT, "arguments": {"status": "other"}}}],
        [{"function": {"name": COUNT, "arguments": {"status": "scheduled"}}}] * 2,
    ],
)
def test_malformed_model_decisions_stop_before_mcp(calls):
    async def exercise():
        transport = httpx.MockTransport(
            lambda _: httpx.Response(200, json={"message": {"tool_calls": calls}})
        )
        async with httpx.AsyncClient(base_url="http://localhost", transport=transport) as client:
            agent = Agent(Ollama(client), AsyncMock())
            assert "Total:" not in await agent.ask("Quantas consultas hoje?", DAY)
            agent.call.assert_not_called()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "question", ["qnts consultas marcadas tem hj?", "QTAS consultas HJ?", "qtos agendamentos hj?"]
)
def test_informal_count(question, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    agent = Agent(AsyncMock(), AsyncMock())
    agent.model.choose.return_value = (COUNT, {"status": "scheduled"})
    agent.call.return_value = Evidence(total=0, filters={})
    assert "Total: 0" in asyncio.run(agent.ask(question, DAY))
    assert agent.calls == [
        (COUNT, {"date_from": "2026-05-11", "date_to": "2026-05-11", "status": "scheduled"})
    ]


def test_missing_period_and_reset(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    agent = Agent(AsyncMock(), AsyncMock())
    agent.model.choose.return_value = (COUNT, {"status": "scheduled"})
    agent.call.return_value = Evidence(total=3, filters={})
    assert "AgentBridge" in asyncio.run(agent.ask("qm é vc?", DAY))
    assert "período" in asyncio.run(agent.ask("qnts consultas marcadas tem?", DAY))
    agent.model.choose.assert_not_called()
    assert "Total: 3" in asyncio.run(agent.ask("hj", DAY))
    agent.model.choose.assert_awaited_once()
    assert agent.model.choose.await_args.args[0] == "quantas consultas marcadas tem"
    assert "scheduled" in agent.model.choose.await_args.args[1]
    asyncio.run(agent.ask("Quantas consultas?", DAY))
    agent.reset()
    assert "Total:" not in asyncio.run(agent.ask("hj", DAY))


def test_topic_change_discards_pending_date():
    agent = Agent(AsyncMock(), AsyncMock())
    for q in ("Quantas consultas?", "qm é vc?", "hj"):
        asyncio.run(agent.ask(q, DAY))
    agent.call.assert_not_called()
    agent.model.choose.assert_not_called()


@pytest.mark.parametrize(
    "q",
    [
        "Quantas consultas com Ana Luz hoje?",
        "Consultas de Bruno Sol amanhã?",
        "Quantas consultas sem canceladas amanhã?",
    ],
)
def test_never_broaden_scope(q):
    agent = Agent(AsyncMock(), AsyncMock())
    agent.model.choose.return_value = (COUNT, {"status": "scheduled"})
    asyncio.run(agent.ask(q, DAY))
    agent.call.assert_not_called()


@pytest.mark.parametrize(
    ("question", "filtered"),
    [
        ("Quantas consultas de 22/12/2026 a 2026-12-23?", "Quantas consultas?"),
        ("Quantos agendamentos em todas as datas?", "Quantos agendamentos?"),
        ("Consultas de Ana Luz depois de amanhã?", "Consultas de Ana Luz?"),
        ("Quantas consultas concluídas ontem?", "Quantas consultas concluídas?"),
        ("Consultas em todo o período em todos os status?", "Consultas em todos os status?"),
    ],
)
def test_only_host_owns_dates(question, filtered):
    from agentbridge.policy import without_period

    assert without_period(question) == filtered
