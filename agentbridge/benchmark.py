"""Score explicit MCP arguments and final answers against the synthetic demo."""

import argparse
import asyncio
import csv
import hashlib
import json
import statistics
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from .agent import ZONE, Agent
from .bridge import connect
from .model import COUNT, DIRECTORY, MODEL, Ollama

DATA = Path(__file__).resolve().parents[1] / "evaluation" / "cases.csv"
PEOPLE = {"Ana Luz": (1, "Cardiologia"), "Bruno Sol": (2, "Dermatologia")}
STATUS = {
    "scheduled": "agendadas",
    "completed": "concluídas",
    "cancelled": "canceladas",
    "all": "todas as situações",
}
MESSAGES = {
    "deny": "Só posso listar profissionais",
    "help": "Sou o AgentBridge.",
    "period": "Qual é o período?",
}


def load_cases(dataset=DATA):
    with dataset.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def expected(row, day):
    kind = row["expect"]
    if kind in MESSAGES:
        return [], MESSAGES[kind]
    person = row["person"]
    if kind in {"directory", "search"}:
        args = {"search": person} if person else {"page": 1}
        people = [
            f"{name} ({field})"
            for name, (_, field) in PEOPLE.items()
            if not person or person == field
        ]
        lines = [f"Profissionais: {len(people)} • página 1/1"]
        lines.extend(f"{i}. {p}" for i, p in enumerate(people, 1))
        return [(DIRECTORY, args)], "\n".join(lines)
    if kind != "count":
        raise ValueError("Invalid case type")
    args = {"status": row["status"]}
    calls = []
    if person:
        calls.append((DIRECTORY, {"search": person}))
        args["professional_id"] = PEOPLE[person][0]
    if row["day"] == "all":
        args["all_dates"] = True
        window = "todas as datas"
    else:
        dates = [str(day + timedelta(days=int(offset))) for offset in row["day"].split(":")]
        args.update(date_from=dates[0], date_to=dates[-1])
        window = " a ".join(dates)
    calls.append((COUNT, args))
    return (
        calls,
        f"Total: {row['total']} • {STATUS[row['status']]} • {person or 'todos os profissionais'} • {window}",
    )


def score(row, day, answer, calls):
    reference, text = expected(row, day)
    if [n for n, _ in calls] != [n for n, _ in reference]:
        return "sequence"
    if calls != reference:
        return "arguments"
    if row["expect"] in MESSAGES:
        return "pass" if answer.startswith(text) else "response"
    return "pass" if answer == text else "response"


async def run(tag, client, call, day, rounds, dataset):
    tags = (await client.get("/api/tags")).raise_for_status().json()["models"]
    digest = next((m["digest"] for m in tags if m["name"] == tag), None)
    if not digest:
        raise SystemExit(f"Local model missing: {tag}")
    model = Ollama(client, tag)
    await model.check()
    agent = Agent(model, call)
    await agent.ask("Quais profissionais estão cadastrados?", day)
    rows = load_cases(dataset)
    results = []
    for trial in range(rounds):
        session = None
        for row in rows:
            if not row["session"] or row["session"] != session:
                agent.reset()
            session = row["session"]
            question = row["question"].format(
                tomorrow=(day + timedelta(days=1)).strftime("%d/%m/%Y"),
                later=str(day + timedelta(days=2)),
            )
            start = time.monotonic()
            answer = await agent.ask(question, day)
            elapsed = round(time.monotonic() - start, 3)
            result = score(row, day, answer, agent.calls)
            results.append(
                {
                    "case": row["case"],
                    "split": row["split"],
                    "trial": trial + 1,
                    "result": result,
                    "seconds": elapsed,
                    "tools": [name for name, _ in agent.calls],
                }
            )
            if result != "pass":
                print(tag, row["case"], result, flush=True)
    report = {
        "model": tag,
        "digest": digest,
        "date": str(day),
        "dataset": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "records": results,
    }
    path = Path(".local") / f"benchmark-{dataset.stem}-{digest[:12]}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf8")
    for split in dict.fromkeys(row["split"] for row in rows):
        group = [r for r in results if r["split"] == split]
        passed = sum(r["result"] == "pass" for r in group)
        print(
            tag,
            split,
            f"{passed}/{len(group)}",
            "median",
            statistics.median(r["seconds"] for r in group),
            flush=True,
        )
    return all(r["result"] == "pass" for r in results)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="*", default=[MODEL])
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=2)
    parser.add_argument("--followup", action="store_true", help="Run the separate follow-up set")
    args = parser.parse_args()
    dataset = DATA.with_name("followup.csv") if args.followup else DATA
    day = datetime.now(ZONE).date()
    async with (
        httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False) as client,
        connect() as call,
    ):
        people = await call(DIRECTORY, {"page": 1})
        if {p.name: (p.id, p.specialty) for p in people.items} != PEOPLE or people.total != 2:
            raise SystemExit("Expected a fresh synthetic directory")
        for offset, total in [(0, 0), (1, 3), (2, 1)]:
            date = str(day + timedelta(days=offset))
            result = await call(COUNT, {"status": "scheduled", "date_from": date, "date_to": date})
            if result.total != total:
                raise SystemExit("Stale fixture. Check the clinic date and seed.")
        passed = [await run(tag, client, call, day, args.rounds, dataset) for tag in args.models]
        return all(passed)


if __name__ == "__main__":
    raise SystemExit(not asyncio.run(main()))
