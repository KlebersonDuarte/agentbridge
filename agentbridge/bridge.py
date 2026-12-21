"""One local MCP child per session. Validate all projected evidence."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel, ConfigDict, Field

from .model import COUNT, DIRECTORY

Label = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[^\p{Cc}\p{Cf}]+$")]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Person(Strict):
    id: int = Field(gt=0)
    name: Label
    specialty: Label | None


class Page(Strict):
    items: list[Person] = Field(max_length=20)
    total: int = Field(ge=0)
    page: int = Field(gt=0)
    pages: int = Field(ge=0)
    limit: int = Field(ge=20, le=20)


class Evidence(Strict):
    total: int = Field(ge=0)
    filters: dict


class ToolFailure(Exception):
    pass


@asynccontextmanager
async def connect(port=18761):
    entry = Path(__file__).resolve().parents[1] / "dist" / "index.js"
    params = StdioServerParameters(
        command="node", args=[str(entry)], env={"BRIDGE_PORT": str(port)}
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        schemas = {t.name: t.inputSchema for t in (await client.list_tools()).tools}
        expected = {
            DIRECTORY: {"search": "string", "page": "integer"},
            COUNT: {
                "professional_id": "integer",
                "date_from": "string",
                "date_to": "string",
                "status": "string",
                "all_dates": "boolean",
            },
        }
        for name, fields in expected.items():
            schema = schemas[name]
            types = {k: v.get("type") for k, v in schema["properties"].items()}
            required = {"status"} if name == COUNT else set()
            if types != fields or set(schema.get("required", [])) != required:
                raise RuntimeError("MCP schema mismatch")

        async def call(name, args):
            if name not in expected or set(args) - expected[name].keys():
                raise ValueError("Unknown tool or argument")
            result = await client.call_tool(name, args)
            if result.isError:
                reason = getattr(result.content[0], "text", "") if result.content else ""
                raise ToolFailure(
                    reason
                    if reason in {"access_denied", "invalid_evidence", "contract_error"}
                    else "unavailable"
                )
            if name == DIRECTORY:
                page = Page.model_validate(result.structuredContent)
                if (
                    page.page != args.get("page", 1)
                    or page.pages != (page.total + 19) // 20
                    or len(page.items) != min(20, max(0, page.total - 20 * (page.page - 1)))
                ):
                    raise ValueError("Inconsistent page")
                return page
            data = Evidence.model_validate(result.structuredContent)
            if data.filters != args:
                raise ValueError("Wrong filters")
            return data

        yield call
