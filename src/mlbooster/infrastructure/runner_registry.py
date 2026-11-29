"""The assistants that can run the web search, and which one a request goes to."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence

from mlbooster.application.ports import ResearchRunner
from mlbooster.domain.errors import InvalidInput

PREFERENCE_VAR = "MLBOOSTER_ASSISTANT"
# A command started from inside an assistant carries that assistant's marker: the search then runs in the same one.
HOST_MARKERS = (("CLAUDECODE", "claude"), ("CODEX_THREAD_ID", "codex"))


class RunnerRegistry:
    """Adding an assistant = one `SupervisedRunner` subclass and one entry in bootstrap.py."""

    def __init__(self, runners: Sequence[ResearchRunner], environ: Mapping[str, str] | None = None):
        self._runners = {runner.assistant: runner for runner in runners}
        self._environ = os.environ if environ is None else environ

    def options(self) -> list[dict]:
        """Every assistant with its readiness; local checks only, no tokens."""
        preferred = self._preferred()
        out = []
        for runner in self._runners.values():
            ready = runner.readiness()
            out.append({
                "id": runner.assistant, "label": runner.label, "ready": ready.ready,
                "reason": ready.reason, "next_step": ready.next_step, "preferred": runner.assistant == preferred,
            })  # fmt: skip
        return out

    def select(self, assistant: str | None = None) -> ResearchRunner:
        """The named assistant, else the preferred one, else the first that is ready. A named or preferred assistant is
        never swapped for another: the user decides whose plan a search uses."""
        wanted = assistant or self._preferred()
        if wanted is not None:
            if wanted not in self._runners:
                raise InvalidInput(f"Bilinmeyen araç: {wanted}. Seçenekler: {', '.join(self._runners)}")
            return self._runners[wanted]
        runners = list(self._runners.values())
        return next((r for r in runners if r.readiness().ready), runners[0])

    def _preferred(self) -> str | None:
        named = (self._environ.get(PREFERENCE_VAR) or "").strip().lower()
        if named:
            return named
        return next((assistant for var, assistant in HOST_MARKERS if self._environ.get(var) and assistant in self._runners), None)
