"""The contract every assistant relies on: fully described tools, the same surface for old and new protocol versions,
and guides that are reachable through the Skills extension, as resources and through a tool."""

import asyncio
import hashlib
import json
import re
import subprocess
import sys
import threading
from typing import Any, Literal

import pytest
from mcp.client import Client
from mcp.shared.exceptions import MCPError
from mcp_types import Request, RequestParams
from pydantic import BaseModel, ConfigDict

from mlbooster.application.use_cases.skills import SkillLibrary
from mlbooster.bootstrap import Container
from mlbooster.infrastructure.skill_library import PackagedSkills
from mlbooster.interfaces import mcp_server
from mlbooster.interfaces.mcp_skills import EXTENSION

MODES = ["auto", "legacy"]
GUIDES = {
    "sector-analysis", "data-quality-audit", "data-prep", "feature-engineering", "evds-series-discovery", "market-share",
    "share-research",
}  # fmt: skip


class NoNetwork:
    def available(self):
        return set()

    def create(self, source):
        raise AssertionError("a description call opened a provider")


@pytest.fixture(autouse=True)
def offline(catalog_repo, monkeypatch):
    box = Container(catalog=catalog_repo, providers=NoNetwork(), observations=None, panels=None, overrides=catalog_repo)
    monkeypatch.setattr(mcp_server, "container", lambda: box)


def talk(mode: str, steps):
    async def main():
        async with Client(mcp_server.server, mode=mode) as client:
            return await steps(client)

    return asyncio.run(asyncio.wait_for(main(), 60))


def test_every_tool_is_fully_described():
    tools = talk("auto", lambda c: c.list_tools()).tools
    names = [t.name for t in tools]
    assert len(names) == len(set(names))
    problems = []
    for tool in tools:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tool.name):
            problems.append(f"{tool.name}: name is not accepted by every client")
        if not tool.title or len(tool.description or "") < 30 or tool.annotations is None or not tool.output_schema:
            problems.append(f"{tool.name}: title, description, annotations or output schema missing")
        for name, schema in tool.input_schema.get("properties", {}).items():
            if not schema.get("description"):
                problems.append(f"{tool.name}.{name}: no description")
    assert not problems


def test_both_protocol_eras_serve_the_same_surface():
    async def surface(c):
        return (
            [t.name for t in (await c.list_tools()).tools], [p.name for p in (await c.list_prompts()).prompts],
            [str(r.uri) for r in (await c.list_resources()).resources],
            [t.uri_template for t in (await c.list_resource_templates()).resource_templates],
        )  # fmt: skip

    modern, legacy = talk("auto", surface), talk("legacy", surface)
    assert modern == legacy


@pytest.mark.parametrize("mode", MODES)
def test_guides_are_readable_by_tool_and_by_resource(mode):
    async def steps(c):
        overview = (await c.call_tool("get_skill", {})).structured_content["skills"]
        assert {s["name"] for s in overview} == GUIDES
        for skill in overview:
            for file in skill["documents"]:
                by_tool = (await c.call_tool("get_skill", {"name": skill["name"], "document": file})).structured_content
                by_resource = await c.read_resource(f"skill://{skill['name']}/{file}")
                assert by_tool["text"] == by_resource.contents[0].text and by_tool["text"].strip()
        index = json.loads((await c.read_resource("mlbooster://skills")).contents[0].text)
        assert {s["uri"] for s in index} == {f"skill://{name}/SKILL.md" for name in GUIDES}
        unknown = await c.call_tool("get_skill", {"name": "yok"})
        outside = await c.call_tool("get_skill", {"name": "data-prep", "document": "../../../pyproject.toml"})
        assert unknown.is_error and outside.is_error

    talk(mode, steps)


class _Result(BaseModel):
    model_config = ConfigDict(extra="allow")


class _Params(RequestParams):
    uri: str | None = None


class _ListSkills(Request[_Params, Literal["skills/list"]]):
    method: Literal["skills/list"] = "skills/list"


class _GetSkill(Request[_Params, Literal["skills/get"]]):
    method: Literal["skills/get"] = "skills/get"


def test_skills_extension_lists_every_file_with_its_digest():
    async def steps(c):
        assert EXTENSION in c.server_capabilities.extensions
        listed = (await c.session.send_request(_ListSkills(params=_Params()), _Result)).model_dump()["skills"]
        assert {e["frontmatter"]["name"] for e in listed} == GUIDES
        for entry in listed:
            assert entry["uri"] == f"skill://{entry['frontmatter']['name']}/SKILL.md"
            assert entry["uri"] in {f["uri"] for f in entry["resources"]}
            for file in entry["resources"]:
                data = (await c.read_resource(file["uri"])).contents[0].text.encode("utf-8")
                assert file["size"] == len(data) and file["digest"] == f"sha256:{hashlib.sha256(data).hexdigest()}"
        one: Any = await c.session.send_request(_GetSkill(params=_Params(uri=listed[0]["uri"])), _Result)
        assert one.model_dump()["skill"] == listed[0]
        with pytest.raises(MCPError):
            await c.session.send_request(_GetSkill(params=_Params(uri="skill://yok/SKILL.md")), _Result)

    talk("auto", steps)


def test_guides_name_only_tools_that_exist():
    tools = {t.name for t in talk("auto", lambda c: c.list_tools()).tools}
    for skill in SkillLibrary(PackagedSkills()).all():
        if skill.name == "share-research":  # the research guide also names web tools of the host assistant
            continue
        called = set(re.findall(r"`([a-z]+(?:_[a-z]+)+)\(", skill.files["SKILL.md"]))
        assert called <= tools, (skill.name, called - tools)
    instructions = mcp_server.server.instructions
    assert all(name in instructions for name in GUIDES)
    opening = instructions[:512]  # what a client may read before it picks a tool
    assert "list_sources" in opening and "get_skill" in opening and "tahmin etmeyin" in opening


@pytest.mark.parametrize("version", ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"])
def test_older_protocol_versions_work_over_stdio(version):
    """The real process, spoken to the way an older client does it."""
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]  # fmt: skip
    process = subprocess.Popen(
        [sys.executable, "-m", "mlbooster.interfaces.mcp_server"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
    )  # fmt: skip
    watchdog = threading.Timer(60, process.kill)  # a silent server must fail the test, not hang it
    watchdog.start()
    replies = {}
    try:
        for message in messages:
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()
            if "id" in message:
                reply = json.loads(process.stdout.readline())
                replies[reply["id"]] = reply["result"]
    finally:
        watchdog.cancel()
        process.kill()
        process.communicate(timeout=10)
    assert replies[1]["protocolVersion"] == version
    assert {"get_skill", "build_panel"} <= {t["name"] for t in replies[2]["tools"]}
