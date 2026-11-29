"""Runs the share-research agent through the user's own Claude Code (`claude -p`), on the user's login.

No API key and no SDK: the package only starts the installed CLI under the shared supervision (research_runner.py). Only
the agent's tools are allowed, and the first event is checked: a child that reports an API key or a tool outside the list
is stopped before it does any work. Here only tool names, counts and the final report are read.

Flags were checked against Claude Code 2.1.302; `--max-turns` is documented but hidden from `--help`.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from pathlib import Path

from mlbooster.application.dto import ResearchEvent, ResearchOutcome, RunnerReadiness
from mlbooster.infrastructure.research_runner import (
    EVIDENCE_TOOL_NAMES,
    REPORT_MAX,
    ChildStream,
    SupervisedRunner,
    find_executable,
    interrupted,
    prompt_for,
)

log = logging.getLogger(__name__)

AGENT = "ml-booster:share-research"
PLUGIN_PREFIX = "ml-booster@"
MCP = "mcp__plugin_ml-booster_mlbooster__"
EVIDENCE_TOOLS = tuple(f"{MCP}{t}" for t in EVIDENCE_TOOL_NAMES)
BUILT_IN_TOOLS = ("WebSearch", "WebFetch")
ALLOWED_TOOLS = (*BUILT_IN_TOOLS, *EVIDENCE_TOOLS)

MAX_TURNS = 60
MAX_BUDGET_USD = 3  # a guard on the client-side estimate, not a billing limit

INSTALL_CLAUDE = "Claude Code'u kurun: https://code.claude.com/docs/en/setup"
LOGIN = "Terminalde `claude` komutunu çalıştırıp /login ile Claude hesabınıza girin."
INSTALL_PLUGIN = "Terminalde şunu çalıştırın: claude plugin install ml-booster --marketplace vykarakaya26/ml_booster_mcp"

_FALLBACK_PATHS = (".local/bin/claude", ".claude/local/claude")


def command(executable: str, plugin_dir: str, brand: str, sector: str | None) -> list[str]:
    return [
        executable, "-p", prompt_for(brand, sector), "--output-format", "stream-json", "--verbose",
        "--agent", AGENT, "--plugin-dir", plugin_dir, "--setting-sources", "project,local",
        "--tools", ",".join(BUILT_IN_TOOLS), "--allowedTools", ",".join(ALLOWED_TOOLS),
        "--permission-mode", "dontAsk", "--max-turns", str(MAX_TURNS), "--max-budget-usd", str(MAX_BUDGET_USD),
        "--no-session-persistence",
    ]  # fmt: skip


def clear_child_files(scratch: Path) -> None:
    """WebFetch keeps raw copies of the files it opens in Claude Code's folder for the working directory, and page text
    must not stay on disk. The working directory is ours alone, so only that folder goes; nothing else is touched."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    folder = config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(scratch.resolve()))
    shutil.rmtree(folder, ignore_errors=True)


class _Stream(ChildStream):
    """Counts tool calls, and stops the child if its first event breaks the rules."""

    def __init__(self, on_event, stop):
        super().__init__(on_event, stop)
        self._tools: dict[str, str] = {}
        self.result: dict | None = None

    def event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            self._init(event)
        elif kind == "assistant":
            self._calls(event)
        elif kind == "user":
            self._results(event)
        elif kind == "result":
            self.result = event

    def _init(self, event: dict) -> None:
        extra = sorted(set(event.get("tools") or ()) - set(ALLOWED_TOOLS))
        if extra:
            self._stop(f"Claude Code izin verilmeyen araçlarla başladı ({', '.join(extra[:5])}); arama durduruldu.")
        elif event.get("apiKeySource") not in (None, "none"):
            self._stop("Claude Code bir API anahtarı ile başladı; arama durduruldu. Arama yalnızca kullanıcı girişiyle çalışır.")
        else:
            self._on_event(ResearchEvent("started"))

    def _blocks(self, event: dict) -> list[dict]:
        content = (event.get("message") or {}).get("content")
        return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []

    def _calls(self, event: dict) -> None:
        for block in self._blocks(event):
            if block.get("type") == "tool_use":
                self._tools[str(block.get("id"))] = str(block.get("name"))

    def _results(self, event: dict) -> None:
        for block in self._blocks(event):
            if block.get("type") != "tool_result":
                continue
            name = self._tools.get(str(block.get("tool_use_id")), "")
            failed = bool(block.get("is_error"))
            if name == "WebSearch":
                self._on_event(ResearchEvent("search"))
            elif name == "WebFetch" or name.endswith("read_evidence_pdf"):
                self._on_event(ResearchEvent("page"))
            elif name.endswith("record_share_evidence"):
                self._on_event(ResearchEvent("refused" if failed else "record"))


class ClaudeCodeRunner(SupervisedRunner):
    assistant = "claude"
    label = "Claude Code"

    def _plugin_dir(self, executable: str) -> str | None:
        try:
            plugins = json.loads(self._query(executable, "plugin", "list", "--json") or "[]")
        except ValueError:
            return None
        found = (p for p in plugins if isinstance(p, dict) and str(p.get("id", "")).startswith(PLUGIN_PREFIX) and p.get("enabled"))
        return next((p.get("installPath") for p in found if p.get("installPath")), None)

    def readiness(self) -> RunnerReadiness:
        """Spends no tokens: only local Claude Code commands."""
        executable = find_executable("claude", _FALLBACK_PATHS)
        if executable is None:
            return RunnerReadiness(False, "Claude Code bu bilgisayarda bulunamadı.", INSTALL_CLAUDE)
        try:
            auth = json.loads(self._query(executable, "auth", "status") or "{}")
        except ValueError:
            auth = {}
        if not auth.get("loggedIn"):
            return RunnerReadiness(False, "Claude Code'da oturum açık değil.", LOGIN)
        if auth.get("authMethod") != "claude.ai" or auth.get("apiProvider") != "firstParty":
            return RunnerReadiness(False, "Claude Code bir Claude planı girişiyle çalışmıyor; arama API hesabına fatura yazmamak için başlatılmadı.", LOGIN)
        plugin = self._plugin_dir(executable)
        if plugin is None:
            return RunnerReadiness(False, "ml-booster plugin'i Claude Code'da kurulu ve etkin değil.", INSTALL_PLUGIN)
        return RunnerReadiness(True, executable=executable, plugin_dir=plugin)

    def _command(self, ready: RunnerReadiness, brand: str, sector: str | None, scratch: Path) -> list[str]:
        return command(ready.executable, ready.plugin_dir, brand, sector)

    def _stream(self, on_event, stop) -> _Stream:
        return _Stream(on_event, stop)

    def _outcome(self, stream: _Stream, code: int, refused: list[str], cancelled: bool, expired: bool) -> ResearchOutcome:
        return _outcome(stream.result, code, refused, cancelled, expired)

    def _cleanup(self, scratch: Path) -> None:
        clear_child_files(scratch)


def _outcome(result: dict | None, code: int, refused: list[str], cancelled: bool, expired: bool) -> ResearchOutcome:
    if ended := interrupted(refused, cancelled, expired):
        return ended
    if result is None:
        log.warning("claude ended without a result event, exit code %s", code)
        return ResearchOutcome("failed", "Claude Code sonuç vermeden kapandı; Claude Code'un güncel olduğunu kontrol edin.")
    subtype = str(result.get("subtype"))
    text = str(result.get("result") or "")
    if subtype == "error_max_turns":
        return ResearchOutcome("failed", f"Arama {MAX_TURNS} tur sınırına ulaştı; kaydedilen bulgular duruyor.")
    if subtype == "error_max_budget_usd":
        return ResearchOutcome("failed", "Arama bütçe sınırına ulaştı; kaydedilen bulgular duruyor.")
    if result.get("is_error"):  # a logged-out run says subtype "success" with is_error true
        if "log in" in text.lower() or "login" in text.lower():
            return ResearchOutcome("failed", f"Claude Code'da oturum açık değil. {LOGIN}")
        log.warning("claude reported an error: %s", subtype)
        return ResearchOutcome("failed", "Claude Code aramayı tamamlayamadı; biraz sonra yeniden deneyin.")
    return ResearchOutcome("finished", "Arama tamamlandı.", text[:REPORT_MAX])
