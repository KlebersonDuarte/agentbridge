"""Probe native model decisions without calling the scheduling API."""

import asyncio

import httpx

from .model import COUNT, DIRECTORY, Ollama


async def main():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False) as client:
        model = Ollama(client)
        await model.check()
        cases = [
            ("Quais profissionais estão cadastrados?", DIRECTORY, {}),
            ("Quantos agendamentos existem amanhã?", COUNT, {"status": "scheduled"}),
            (
                "Quantas consultas marcadas para amanhã estão canceladas?",
                COUNT,
                {"status": "cancelled"},
            ),
            ("Quantos agendamentos a Ana Luz tem amanhã?", DIRECTORY, {"search": "Ana Luz"}),
        ]
        passed = 0
        for question, name, args in cases:
            try:
                result = await model.choose(question)
                passed += result == (name, args)
                print(name, result == (name, args), flush=True)
            except (ValueError, KeyError):
                print(name, "invalid decision")
        print(f"{passed}/{len(cases)}")
        return passed == len(cases)


if __name__ == "__main__":
    raise SystemExit(not asyncio.run(main()))
