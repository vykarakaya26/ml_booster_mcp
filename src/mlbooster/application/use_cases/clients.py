"""Connecting an AI client to ML Booster: how to register the MCP server, and installing the skills where the client
looks for them. The same server, tools and skills serve every client."""

from __future__ import annotations

from mlbooster.application.ports import ClientIntegrator
from mlbooster.application.use_cases.skills import SkillLibrary
from mlbooster.domain.errors import InvalidInput


class SetupClient:
    def __init__(self, integrator: ClientIntegrator):
        self._integrator = integrator

    def clients(self) -> list[str]:
        return self._integrator.clients()

    def __call__(self, client: str) -> str:
        """The configuration to add, as text. Nothing on the computer is changed."""
        return self._integrator.instructions(self._known(client, self._integrator.clients()))

    @staticmethod
    def _known(client: str, known: list[str]) -> str:
        name = client.strip().lower()
        if name not in known:
            raise InvalidInput(f"Bilinmeyen istemci. Seçenekler: {', '.join(known)}")
        return name


class InstallSkills:
    def __init__(self, integrator: ClientIntegrator):
        self._integrator = integrator

    def targets(self) -> list[str]:
        return self._integrator.skill_targets()

    def __call__(self, client: str | None = None, project: str | None = None) -> dict:
        """Installs for one client (user folder) or into one project's `.agents/skills`."""
        if (client is None) == (project is None):
            raise InvalidInput("--client ya da --project seçeneklerinden tam olarak birini verin")
        if client is not None:
            client = SetupClient._known(client, self._integrator.skill_targets())
        return self._integrator.install_skills(client, project)


class PackageSkills:
    def __init__(self, library: SkillLibrary, integrator: ClientIntegrator):
        self._library = library
        self._integrator = integrator

    def __call__(self, folder: str) -> dict:
        """Writes the MCP guides as ZIP files into `folder`, for apps where skills are uploaded by hand."""
        if not folder.strip():
            raise InvalidInput("ZIP dosyalarının yazılacağı klasörü verin")
        return self._integrator.package_skills(self._library.all(), folder)
