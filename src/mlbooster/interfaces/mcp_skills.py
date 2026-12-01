"""The guides over MCP: the Skills extension (SEP-2640: skills/list, skills/get), the same files as skill:// resources,
and an index resource. Clients without the extension or without resources use the get_skill tool."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from mcp.server.extension import Extension, MethodBinding
from mcp.server.mcpserver import MCPServer
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, RequestParams

from mlbooster.application.dto import Skill
from mlbooster.application.use_cases.skills import MAIN_FILE, SkillLibrary
from mlbooster.domain.errors import DomainError

EXTENSION = "io.modelcontextprotocol/skills"
TTL_MS = 3_600_000  # the guides change only with a new installation


def skill_uri(name: str, file: str = MAIN_FILE) -> str:
    return f"skill://{name}/{file}"


def skill_entry(skill: Skill) -> dict[str, Any]:
    """One catalog entry: the frontmatter as written and every file with its digest and size."""
    files = []
    for path, text in skill.files.items():
        data = text.encode("utf-8")
        files.append({"uri": skill_uri(skill.name, path), "digest": f"sha256:{hashlib.sha256(data).hexdigest()}", "size": len(data)})
    return {"uri": skill_uri(skill.name), "frontmatter": dict(skill.frontmatter), "resources": files}


class _ListParams(RequestParams):
    cursor: str | None = None


class _GetParams(RequestParams):
    uri: str


class SkillsExtension(Extension):
    identifier = EXTENSION

    def __init__(self, library: Callable[[], SkillLibrary]):
        self._library = library

    def methods(self) -> list[MethodBinding]:
        return [MethodBinding("skills/list", _ListParams, self._list), MethodBinding("skills/get", _GetParams, self._get)]

    async def _list(self, ctx: Any, params: _ListParams) -> dict[str, Any]:
        entries = [skill_entry(s) for s in self._library().all()]  # one page: the list is short
        return {"resultType": "complete", "skills": entries, "ttlMs": TTL_MS, "cacheScope": "private"}

    async def _get(self, ctx: Any, params: _GetParams) -> dict[str, Any]:
        for skill in self._library().all():
            if skill_uri(skill.name) == params.uri:
                return {"resultType": "complete", "skill": skill_entry(skill)}
        raise MCPError(INVALID_PARAMS, "Bu adreste bir yönerge yok")


def register_skills(server: MCPServer, library: Callable[[], SkillLibrary]) -> None:
    def read(skill: str, file: str) -> str:
        try:
            return library().read(skill, file)
        except DomainError as exc:
            raise ValueError(str(exc)) from None

    @server.resource("mlbooster://skills", title="Analiz yönergeleri", mime_type="application/json")
    def skills() -> str:
        """Analiz yönergeleri, açıklamaları ve skill:// adresleri."""
        entries = [item | {"uri": skill_uri(item["name"])} for item in library().overview()]
        return json.dumps(entries, ensure_ascii=False, indent=2)

    @server.resource("skill://{skill}/SKILL.md", title="Analiz yönergesi", mime_type="text/markdown")
    def skill_document(skill: str) -> str:
        """Bir analiz yönergesinin ana belgesi."""
        return read(skill, MAIN_FILE)

    @server.resource("skill://{skill}/references/{file}", title="Yönergenin başvuru belgesi", mime_type="text/markdown")
    def skill_reference(skill: str, file: str) -> str:
        """Bir analiz yönergesinin başvurduğu belge."""
        return read(skill, f"references/{file}")
