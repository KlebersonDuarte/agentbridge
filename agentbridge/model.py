"""Local model boundary. Never send API payloads or credentials to the model."""

from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

MODEL = "qwen2.5:7b-instruct"
DIRECTORY = "list_professionals"
COUNT = "count_appointments"


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    search: str | None = Field(default=None, min_length=1, max_length=100)


class Count(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["scheduled", "cancelled", "completed", "all"]


class Ollama:
    def __init__(self, client: httpx.AsyncClient, model: str = MODEL):
        self.client = client
        self.model = model
        self.thinking = False

    async def check(self):
        info = await self.client.post("/api/show", json={"model": self.model}, timeout=8)
        capabilities = info.raise_for_status().json()["capabilities"]
        self.thinking = "thinking" in capabilities
        if "tools" not in capabilities:
            raise RuntimeError("Missing tool support")

    async def choose(self, question: str, context: str = ""):
        tools = [
            (
                DIRECTORY,
                "List professionals or resolve a person before counting. Omit search to list everyone.",
                Search,
            ),
            (
                COUNT,
                "Count appointments. Default scheduled. Dates and verified IDs are supplied by the host.",
                Count,
            ),
        ]
        system = (
            "Select exactly one tool. For a named person ALWAYS call list_professionals first "
            "with only the person's name, without titles. If already resolved call count_appointments. "
            "Never invent a name. Canceladas means cancelled, concluídas means completed. "
            "Todos os status or todas as situações means all. For a specialty search use the specialty only. "
            "For unsupported requests do not call tools. " + context
        )
        response = await self.client.post(
            "/api/chat",
            json={
                "model": self.model,
                **({"think": False} if self.thinking else {}),
                "stream": False,
                "options": {"temperature": 0, "num_predict": 128},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": question},
                ],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": name,
                            "description": description,
                            "parameters": schema.model_json_schema(),
                        },
                    }
                    for name, description, schema in tools
                ],
            },
            timeout=75,
        )
        calls = response.raise_for_status().json()["message"].get("tool_calls", [])
        if len(calls) != 1:
            raise ValueError("Expected one action")
        action = calls[0]["function"]
        name = action["name"]
        args = {COUNT: Count, DIRECTORY: Search}[name].model_validate(action["arguments"])
        return name, args.model_dump(exclude_none=True)
