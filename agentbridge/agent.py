"""Bounded LangGraph workflow with session-local, validated context."""

import asyncio
import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import TypedDict
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from mcp.shared.exceptions import McpError

from .bridge import Page, Person, ToolFailure
from .model import COUNT, DIRECTORY
from .policy import (
    Clarify,
    MissingPeriod,
    date_reply,
    fold,
    global_scope,
    normalize,
    period,
    status,
    validate,
    without_period,
)

ZONE = ZoneInfo("America/Sao_Paulo")
LABELS = {
    "scheduled": "agendadas",
    "completed": "concluídas",
    "cancelled": "canceladas",
    "all": "todas as situações",
}


@dataclass
class Context:
    awaiting_date: str | None = None
    person: Person | None = None
    filters: dict | None = None
    directory: dict | None = None


class Turn(TypedDict, total=False):
    question: str
    today: date
    lookup: dict
    filters: dict
    person: Person
    page: Page
    answer: str


def audit(trace, tool, start, outcome):
    root = Path(".local")
    root.mkdir(exist_ok=True)
    day = datetime.now(ZONE).date()
    for path in root.glob("audit-????-??-??.jsonl"):
        if path.is_file() and not path.is_symlink() and path.stat().st_mtime < time.time() - 604800:
            path.unlink()
    event = {
        "trace": trace,
        "tool": tool,
        "elapsed_ms": round((time.monotonic() - start) * 1000),
        "outcome": outcome,
    }
    with (root / f"audit-{day}.jsonl").open("a", encoding="utf8") as stream:
        print(json.dumps(event), file=stream)


def directory_text(page):
    if not page.total:
        return "Nenhum profissional encontrado."
    names = [
        f"{i}. {p.name} ({p.specialty or 'sem especialidade'})" for i, p in enumerate(page.items, 1)
    ]
    return f"Profissionais: {page.total} • página {page.page}/{page.pages}\n" + "\n".join(names)


class Agent:
    def __init__(self, model, call):
        self.model, self.call = model, call
        self.reset()
        graph = StateGraph(Turn)
        graph.add_node("plan", self.plan)
        graph.add_node("lookup", self.lookup)
        graph.add_node("count", self.count)
        graph.add_edge(START, "plan")
        graph.add_conditional_edges("plan", lambda s: "lookup" if "lookup" in s else "count")
        graph.add_conditional_edges("lookup", lambda s: END if "answer" in s else "count")
        graph.add_edge("count", END)
        self.graph = graph.compile()

    def reset(self):
        self.context = Context()
        self.pending = None
        self.calls = []

    async def execute(self, name, args):
        if name not in {DIRECTORY, COUNT} or len(self.calls) >= 3 or (name, args) in self.calls:
            raise ValueError("Execution limit")
        self.calls.append((name, args))
        start = time.monotonic()
        outcome = "failed"
        try:
            result = await self.call(name, args)
            outcome = "ok"
            return result
        except ToolFailure as error:
            outcome = str(error)
            raise
        finally:
            audit(self.trace, name, start, outcome)

    async def plan(self, s):
        question = s["question"]
        old = self.context
        pending, self.pending = self.pending, None
        self.context = Context()
        validate(question)
        question = normalize(question)
        q = fold(question)
        if q.rstrip("?.! ") in {
            "quem e voce",
            "quem e tu",
            "quem voce e",
            "quem e vc",
            "ajuda",
            "o que voce faz",
        }:
            raise Clarify(
                "Sou o AgentBridge. Posso listar profissionais e contar agendamentos. Exemplo: quantas consultas temos hoje?"
            )
        if old.awaiting_date and date_reply(q):
            question = old.awaiting_date.rstrip("?.! ") + " " + question
            q = validate(question)
        if pending and q.isdecimal() and len(q) < 4:
            people, filters = pending
            if not 1 <= int(q) <= len(people):
                raise Clarify("Seleção inválida. Repita a consulta.")
            person = people[int(q) - 1]
            return {"lookup": {"search": person.name}, "person": person, "filters": filters}
        if q.rstrip("?.") in {"proxima pagina", "mais", "seguinte"} and old.directory:
            return {"lookup": {**old.directory, "page": old.directory.get("page", 1) + 1}}
        follow = date_reply(q)
        if follow:
            if not old.filters:
                raise Clarify("Qual consulta você quer fazer?")
            filters = {**period(q, s["today"]), "status": old.filters["status"]}
            if old.person:
                return {
                    "filters": filters,
                    "lookup": {"search": old.person.name},
                    "person": old.person,
                }
            question = f"Quantas consultas {LABELS[filters['status']]}? {question}"
        counting = bool(re.search(r"agendamento|consultas?|atendimento|marcacoes", q)) or follow
        if not counting and not re.search(r"profission|cadastrad|especialidade|medic|doutor", q):
            raise Clarify("Posso consultar profissionais ou contar agendamentos.")
        if counting and not follow:
            try:
                filters = {**period(q, s["today"]), "status": status(q)}
            except MissingPeriod:
                self.context = Context(awaiting_date=question)
                raise
        if counting:
            name, args = await self.model.choose(
                without_period(question),
                f"The host resolved the dates. For a count the only valid status is {filters['status']}.",
            )
        else:
            name, args = await self.model.choose(question)
        if name not in {DIRECTORY, COUNT}:
            raise ValueError("Unauthorized decision")
        if name == DIRECTORY:
            search = args.get("search", "").strip()
            if search and (fold(search) not in q or "%" in search or "_" in search):
                raise Clarify("Confirme o nome ou a especialidade.")
            lookup = {"search": search} if search else {"page": 1}
            if not counting:
                return {"lookup": lookup}
            if not search:
                raise Clarify("Qual é o nome do profissional?")
            return {"lookup": lookup, "filters": filters}
        if not counting or not global_scope(q):
            raise Clarify("Confirme o profissional e o período da consulta.")
        if args.get("status") != filters["status"]:
            raise Clarify("Confirme a situação dos agendamentos.")
        return {"filters": filters}

    async def lookup(self, s):
        page = await self.execute(DIRECTORY, s["lookup"])
        if "filters" not in s:
            return {"answer": directory_text(page), "page": page}
        query = fold(s["lookup"]["search"])
        people = [p for p in page.items if query in fold(p.name)]
        if page.pages > 1:
            raise Clarify("Há vários resultados. Informe um nome mais específico.")
        if "person" in s:
            people = [p for p in people if p == s["person"]]
        if not people:
            raise Clarify("Não encontrei esse profissional. Confira o nome.")
        if len(people) > 1:
            if len({(p.name, p.specialty) for p in people}) != len(people):
                raise Clarify("Há cadastros indistinguíveis. Não consigo escolher com segurança.")
            self.pending = (people, s["filters"])
            choices = "\n".join(
                f"{i}. {p.name} ({p.specialty or '—'})" for i, p in enumerate(people, 1)
            )
            raise Clarify("Qual profissional? Responda com o número.\n" + choices)
        label = LABELS[s["filters"]["status"]]
        name, args = await self.model.choose(
            f"Conte as consultas ({label}) para o profissional já identificado.",
            "Person already resolved. Use count_appointments.",
        )
        if name != COUNT or args.get("status") != s["filters"]["status"]:
            raise Clarify("Não consegui validar a contagem solicitada.")
        return {"person": people[0]}

    async def count(self, s):
        args = s["filters"].copy()
        scope = "todos os profissionais"
        if person := s.get("person"):
            args["professional_id"] = person.id
            scope = person.name
        evidence = await self.execute(COUNT, args)
        window = "todas as datas"
        if "date_from" in args:
            window = args["date_from"]
            if args["date_to"] != window:
                window += " a " + args["date_to"]
        return {
            "answer": f"Total: {evidence.total} • {LABELS[args['status']]} • {scope} • {window}"
        }

    async def ask(self, question, today=None):
        self.trace = uuid4().hex
        self.calls = []
        try:
            with tracing_context(enabled=False):
                async with asyncio.timeout(90):
                    result = await self.graph.ainvoke(
                        {"question": question, "today": today or datetime.now(ZONE).date()}
                    )
            self.context = Context(
                person=result.get("person"),
                filters=result.get("filters"),
                directory=result.get("lookup") if "page" in result else None,
            )
            return result["answer"]
        except Clarify as error:
            return str(error)
        except ToolFailure as error:
            if str(error) == "access_denied":
                return "Acesso negado. Verifique a configuração da API."
            return "Não foi possível validar o retorno da API."
        except TimeoutError:
            return "O tempo da consulta expirou."
        except (ValueError, KeyError, TypeError, OSError, httpx.HTTPError, McpError, RuntimeError):
            return "Não consegui verificar a resposta. Confira os serviços locais e reformule a pergunta."
