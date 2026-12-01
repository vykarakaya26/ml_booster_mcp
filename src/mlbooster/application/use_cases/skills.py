"""The analysis guides every assistant can read: which exist, what each contains and the text of one file. A file is
looked up in the loaded set, never on disk by the name the caller sent."""

from __future__ import annotations

from mlbooster.application.dto import Skill
from mlbooster.application.ports import SkillRepository
from mlbooster.domain.errors import InvalidInput

MAIN_FILE = "SKILL.md"


class SkillLibrary:
    def __init__(self, repository: SkillRepository):
        self._repository = repository
        self._cache: dict[str, Skill] | None = None

    def all(self) -> list[Skill]:
        if self._cache is None:
            self._cache = self._repository.load()
        return list(self._cache.values())

    def get(self, name: str) -> Skill:
        skills = {s.name: s for s in self.all()}
        if name not in skills:
            raise InvalidInput(f"Bilinmeyen yönerge: {str(name)[:60]}. Mevcut yönergeler: {', '.join(skills)}")
        return skills[name]

    def read(self, name: str, file: str = MAIN_FILE) -> str:
        files = self.get(name).files
        if file not in files:
            raise InvalidInput(f"Bu yönergede böyle bir dosya yok: {str(file)[:80]}. Dosyalar: {', '.join(files)}")
        return files[file]

    def overview(self) -> list[dict]:
        return [{"name": s.name, "description": s.description, "documents": list(s.files)} for s in self.all()]
