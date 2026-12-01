"""The guides served over MCP. Each one is written for MCP tools only (assistant_data/skills); the reference documents
it names are the same files the command line skills use, so a method is described once."""

from __future__ import annotations

import re
from collections.abc import Callable
from importlib import resources
from pathlib import Path

import yaml

from mlbooster.application.dto import Skill
from mlbooster.domain.errors import InvalidInput
from mlbooster.infrastructure.client_integration import research_skill, skills_source

REFERENCE = re.compile(r"`references/([a-z0-9-]+\.md)`")
_FRONTMATTER = re.compile(r"\A---\n(?P<yaml>.*?)\n---\n", re.DOTALL)


def _guides_root() -> Path:
    return Path(str(resources.files("mlbooster"))) / "assistant_data" / "skills"


def parse_skill(text: str, files: dict[str, str]) -> Skill:
    match = _FRONTMATTER.match(text)
    frontmatter = yaml.safe_load(match["yaml"]) if match else None
    if not isinstance(frontmatter, dict) or not {"name", "description"} <= set(frontmatter):
        raise InvalidInput("Yönerge dosyasının başlık bilgisi eksik: name ve description gerekir")
    return Skill(frontmatter["name"], frontmatter, {"SKILL.md": text, **files})


class PackagedSkills:
    def __init__(self, guides: Path | None = None, references: Callable[[], Path] = skills_source):
        self._guides = guides
        self._references = references

    def load(self) -> dict[str, Skill]:
        found: dict[str, Skill] = {}
        for folder in sorted((self._guides or _guides_root()).iterdir()):
            if not (folder / "SKILL.md").is_file():
                continue
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
            files = {f"references/{name}": self._reference(folder.name, name) for name in dict.fromkeys(REFERENCE.findall(text))}
            skill = parse_skill(text, files)
            found[skill.name] = skill
        research = parse_skill(research_skill(), {})
        found[research.name] = research
        return found

    def _reference(self, skill: str, name: str) -> str:
        root = self._references()
        for path in (root / skill / "references" / name, root / "_shared" / "references" / name):
            if path.is_file():
                return path.read_text(encoding="utf-8")
        raise InvalidInput(f"Yönergenin başvurduğu belge bulunamadı: {skill}/references/{name}")
