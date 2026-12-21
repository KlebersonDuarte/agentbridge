import asyncio

import httpx

from .agent import Agent
from .bridge import connect
from .model import Ollama


async def main():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False) as client:
        model = Ollama(client)
        try:
            await model.check()
        except (httpx.HTTPError, KeyError, ValueError, RuntimeError):
            raise SystemExit("Check Ollama and qwen2.5:7b-instruct with tools enabled.") from None
        async with connect() as call:
            agent = Agent(model, call)
            print("AgentBridge | Local demo | /reset | /exit")
            while True:
                try:
                    question = input("> ")
                except EOFError:
                    return
                if question == "/exit":
                    return
                if question == "/reset":
                    agent.reset()
                    print("Session cleared.")
                else:
                    print(await agent.ask(question))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except (ExceptionGroup, OSError, RuntimeError):
        raise SystemExit("Check Node.js and MCP contracts. Run npm run build.") from None
