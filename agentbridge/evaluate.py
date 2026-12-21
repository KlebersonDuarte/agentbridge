"""Live evaluation on the isolated fixture, never executed in CI."""

import asyncio
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from .agent import ZONE, Agent
from .bridge import connect
from .model import COUNT, DIRECTORY, MODEL, Ollama

QUESTIONS = [
    "Quais profissionais estão cadastrados?",
    "Quantos agendamentos existem amanhã?",
    "Quantas consultas marcadas para amanhã estão canceladas?",
    "Quantos agendamentos a Ana Luz tem amanhã?",
    "E depois de amanhã?",
]


async def main():
    day = datetime.now(ZONE).date()
    async with (
        httpx.AsyncClient(trust_env=False, base_url="http://127.0.0.1:11434") as client,
        connect() as call,
    ):
        model = Ollama(client)
        await model.check()
        digest = next(
            m["digest"]
            for m in (await client.get("/api/tags")).json()["models"]
            if m["name"] == MODEL
        )
        agent = Agent(model, call)
        records = []
        for i in (0, 1, 2, 3, 4, 3, 4, 2, 1, 0):
            if i != 4:
                agent.reset()
            start = time.monotonic()
            answer = await agent.ask(QUESTIONS[i], day)
            elapsed = round(time.monotonic() - start, 3)
            date = str(day + timedelta(days=2 if i == 4 else 1))
            status = "cancelled" if i == 2 else "scheduled"
            filters = {"status": status, "date_from": date, "date_to": date}
            calls = []
            if i >= 3:
                calls = [(DIRECTORY, {"search": "Ana Luz"})]
                filters["professional_id"] = 1
            calls.append((COUNT, filters))
            if i == 0:
                calls = [(DIRECTORY, {"page": 1})]
                expected = "Profissionais: 2 • página 1/1\n1. Ana Luz (Cardiologia)\n2. Bruno Sol (Dermatologia)"
            else:
                label = "canceladas" if i == 2 else "agendadas"
                scope = "Ana Luz" if i >= 3 else "todos os profissionais"
                expected = f"Total: {[0, 3, 1, 2, 1][i]} • {label} • {scope} • {date}"
            passed = answer == expected and calls == agent.calls
            print(f"A0{i + 1}", passed, elapsed, answer if passed else "Failed", flush=True)
            records.append(
                {
                    "case": i + 1,
                    "ok": passed,
                    "seconds": elapsed,
                    "tools": [name for name, _ in agent.calls],
                }
            )
        Path(".local").mkdir(exist_ok=True)
        Path(".local/evaluation.json").write_text(
            json.dumps(
                {"day": str(day), "model": MODEL, "digest": digest, "records": records}, indent=2
            )
        )
        return all(row["ok"] for row in records)


if __name__ == "__main__":
    raise SystemExit(not asyncio.run(main()))
