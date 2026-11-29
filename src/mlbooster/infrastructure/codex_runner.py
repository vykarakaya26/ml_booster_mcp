"""Runs the web search through the user's own Codex CLI (`codex exec`), on the user's ChatGPT login.

Settings alone do not restrict Codex: its model catalog can force code execution and sub-agent tools on regardless of
feature flags (seen with Codex 0.172.0). The run therefore uses a hardened copy of the catalog, and before every search
the exact same command is pointed at a capture server on this computer. The tools Codex offers the model are read from
that request (no login is sent, no token is spent); if anything outside the allow list is there, or the settings are
rejected (`--strict-config`), the search does not start. The event stream is checked again while the child runs.

The user's config.toml, rules, skills, plugins and MCP servers are not loaded. Codex still reads the user's own global
AGENTS.md; it is instruction text and cannot add a tool.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mlbooster.application.dto import ResearchEvent, ResearchOutcome, RunnerReadiness
from mlbooster.infrastructure.research_runner import (
    EVIDENCE_TOOL_NAMES,
    REPORT_MAX,
    ChildStream,
    Refused,
    SupervisedRunner,
    find_executable,
    interrupted,
    prompt_for,
    research_guide,
)
from mlbooster.infrastructure.settings import ensure_private_dir

log = logging.getLogger(__name__)

MINIMUM_VERSION = (0, 172, 0)  # the version the restrictions were checked against
MCP_NAME = "mlbooster"
PROFILE = "mlbooster_research"
EVIDENCE_TOOLS = tuple(f"mcp__{MCP_NAME}.{t}" for t in EVIDENCE_TOOL_NAMES)
# Codex adds these whenever an MCP server is configured. They read resources of the configured servers only; ours has none.
RESOURCE_TOOLS = ("list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource")
ALLOWED_TOOLS = frozenset({"web_search", *RESOURCE_TOOLS, *EVIDENCE_TOOLS})
REQUIRED_TOOLS = frozenset({"web_search", *EVIDENCE_TOOLS})

DISABLED_FEATURES = (
    "shell_tool", "unified_exec", "unified_exec_tty", "shell_snapshot", "view_image", "code_mode", "code_mode_only",
    "code_mode_host", "sleep_tool", "multi_agent", "multi_agent_v2", "apps", "plugins", "remote_plugin", "hooks",
    "browser_use", "browser_use_external", "browser_use_full_cdp_access", "computer_use", "in_app_browser",
    "image_generation", "tool_suggest", "goals", "skill_search", "skill_mcp_dependency_install", "guardian_approval",
    "workspace_dependencies", "memories",
)  # fmt: skip
# Per-model switches that override the feature flags.
HARDENED_MODEL = {
    "tool_mode": "direct", "multi_agent_version": None, "shell_type": "disabled", "apply_patch_tool_type": None,
    "experimental_supported_tools": [], "supports_search_tool": False, "use_responses_lite": False,
}  # fmt: skip

MAX_TOOL_CALLS = 80  # Codex has no turn limit
PROBE_TIMEOUT_SECONDS = 90
PROBE_BODY_MAX = 4 * 1024 * 1024
CATALOG_FILE = "codex-models.json"
STATE_DIR = "codex-state"

INSTALL_CODEX = "Codex CLI'ı kurun: https://developers.openai.com/codex/cli"
UPDATE_CODEX = "Codex CLI'ı güncelleyin: npm install -g @openai/codex@latest"
LOGIN = "Terminalde `codex login` komutuyla ChatGPT hesabınıza girin."
_FALLBACK_PATHS = (".local/bin/codex", "/opt/homebrew/bin/codex", "/usr/local/bin/codex")


def _toml(value) -> str:
    """A JSON string, number, boolean or list of strings is also a TOML value."""
    return json.dumps(value, ensure_ascii=False)


def overrides(catalog: Path, state: Path, data_dir: Path, guide: str) -> list[str]:
    """Every restriction as `-c key=value`. The capture run and the real run share them."""
    server = f"mcp_servers.{MCP_NAME}"
    settings = [
        *(f"features.{name}=false" for name in DISABLED_FEATURES),
        f"model_catalog_json={_toml(str(catalog))}",
        "agents.enabled=false",
        "tools.experimental_request_user_input.enabled=false",
        'web_search="live"',
        'approval_policy="never"',
        # No tool reads files; should one ever appear, the operating system sandbox still gives it nothing of the user's.
        f"default_permissions={_toml(PROFILE)}",
        f'permissions.{PROFILE}.filesystem={{":minimal"="read"}}',
        "project_doc_max_bytes=0",
        "skills.include_instructions=false",
        "check_for_update_on_startup=false",
        f"sqlite_home={_toml(str(state))}",
        f"log_dir={_toml(str(state / 'log'))}",
        f"developer_instructions={_toml(guide)}",
        f"{server}.command={_toml(sys.executable)}",
        f'{server}.args=["-P","-m","mlbooster.interfaces.mcp_server"]',
        f"{server}.env={{MLBOOSTER_DATA_DIR={_toml(str(data_dir))}}}",
        f"{server}.enabled_tools={_toml(list(EVIDENCE_TOOL_NAMES))}",
        f'{server}.default_tools_approval_mode="approve"',
        f"{server}.required=true",
        f"{server}.startup_timeout_sec=60",
        f"{server}.tool_timeout_sec=300",
    ]
    return [part for setting in settings for part in ("-c", setting)]


def command(executable: str, model: str, settings: list[str], scratch: Path, prompt: str) -> list[str]:
    return [
        executable, "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--strict-config",
        "--skip-git-repo-check", "--cd", str(scratch), "--model", model, *settings, "--", prompt,
    ]  # fmt: skip


def harden_catalog(text: str) -> tuple[str, dict]:
    """(model to run, catalog with every model hardened). A model whose own defaults are closest to the hardened ones is
    preferred, so that the least is changed."""
    catalog = json.loads(text)
    models = [m for m in catalog["models"] if isinstance(m, dict) and m.get("slug")]
    listed = [m for m in models if m.get("visibility") == "list"] or models
    plain = [m for m in listed if not m.get("use_responses_lite") and m.get("tool_mode") in (None, "direct")]
    chosen = (plain or listed)[0]["slug"]
    return chosen, {**catalog, "models": [{**m, **HARDENED_MODEL} for m in models]}


def tool_surface(body: dict) -> set[str]:
    """Names of every tool in one model request, namespaced tools as `namespace.name`."""
    specs = list(body.get("tools") or [])
    for item in body.get("input") or []:
        if isinstance(item, dict):
            specs += item.get("tools") or []
    names: set[str] = set()

    def walk(spec, prefix: str) -> None:
        if not isinstance(spec, dict):
            names.add("?")
            return
        name = spec.get("name") or spec.get("type") or "?"
        if spec.get("type") == "namespace":
            inner = spec.get("tools") or []
            if not inner:
                names.add(f"{prefix}{name}.*")
            for child in inner:
                walk(child, "" if name == "functions" else f"{prefix}{name}.")  # `functions` is the default namespace
        else:
            names.add(prefix + str(name))

    for spec in specs:
        walk(spec, "")
    return names


def capture_tools(build: callable, env: dict[str, str], scratch: Path, timeout: float = PROBE_TIMEOUT_SECONDS) -> set[str] | None:
    """Runs `build(provider_settings)` against a local server and returns the tools of the first request, or None."""
    secret = secrets.token_hex(16)
    captured: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if self.path.startswith(f"/{secret}/") and 0 < length <= PROBE_BODY_MAX and not captured:
                try:
                    captured.append(json.loads(self.rfile.read(length)))
                except ValueError:
                    pass
            self.send_response(400)  # ends the child's turn at once
            self.end_headers()

        def do_GET(self):
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/{secret}/v1"
    provider = f'model_providers.mlbprobe={{name="probe",base_url={_toml(url)},wire_api="responses",request_max_retries=0,stream_max_retries=0}}'
    try:
        subprocess.run(
            build(["-c", 'model_provider="mlbprobe"', "-c", provider]), cwd=scratch, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=timeout,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        server.shutdown()
        server.server_close()
    return tool_surface(captured[0]) if captured and isinstance(captured[0], dict) else None


class _Stream(ChildStream):
    """Counts tool calls from `codex exec --json`, and stops the child on any item outside the rules."""

    HARMLESS = ("reasoning", "todo_list", "error")

    def __init__(self, on_event, stop):
        super().__init__(on_event, stop)
        self.report = ""
        self.completed = False
        self.failure: str | None = None
        self._calls: set[str] = set()

    def event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "thread.started":
            self._on_event(ResearchEvent("started"))
        elif kind in ("item.started", "item.updated", "item.completed"):
            self._item(event.get("item") or {}, done=kind == "item.completed")
        elif kind == "turn.completed":
            self.completed = True
        elif kind == "turn.failed":
            self.failure = str((event.get("error") or {}).get("message") or "")
        elif kind == "error":
            self.failure = self.failure or str(event.get("message") or "")

    def _item(self, item: dict, done: bool) -> None:
        kind = item.get("type")
        if kind == "agent_message":
            if done:
                self.report = str(item.get("text") or "")
        elif kind == "web_search":
            self._count(item)
            if done:
                action = (item.get("action") or {}).get("type")
                self._on_event(ResearchEvent("page" if action in ("open_page", "find_in_page") else "search"))
        elif kind == "mcp_tool_call":
            self._mcp(item, done)
        elif kind not in self.HARMLESS:
            self._stop(f"Codex izin verilmeyen bir işlem denedi ({str(kind)[:40]}); arama durduruldu.")

    def _mcp(self, item: dict, done: bool) -> None:
        server, tool = item.get("server"), str(item.get("tool"))
        if tool not in RESOURCE_TOOLS and (server != MCP_NAME or tool not in EVIDENCE_TOOL_NAMES):
            self._stop(f"Codex izin verilmeyen bir araç çağırdı ({str(server)[:40]}/{tool[:40]}); arama durduruldu.")
            return
        self._count(item)
        if not done:
            return
        failed = item.get("status") == "failed" or bool(item.get("error")) or bool((item.get("result") or {}).get("isError"))
        if tool == "read_evidence_pdf":
            self._on_event(ResearchEvent("page"))
        elif tool == "record_share_evidence":
            self._on_event(ResearchEvent("refused" if failed else "record"))

    def _count(self, item: dict) -> None:
        self._calls.add(str(item.get("id")))
        if len(self._calls) > MAX_TOOL_CALLS:
            self._stop(f"Arama {MAX_TOOL_CALLS} araç çağrısı sınırına ulaştı; kaydedilen bulgular duruyor.")


class CodexRunner(SupervisedRunner):
    assistant = "codex"
    label = "Codex (ChatGPT)"

    def readiness(self) -> RunnerReadiness:
        """Spends no tokens: only local Codex commands."""
        executable = find_executable("codex", _FALLBACK_PATHS)
        if executable is None:
            return RunnerReadiness(False, "Codex CLI bu bilgisayarda bulunamadı.", INSTALL_CODEX)
        found = re.search(r"(\d+)\.(\d+)\.(\d+)", self._query(executable, "--version") or "")
        if not found or tuple(map(int, found.groups())) < MINIMUM_VERSION:
            return RunnerReadiness(False, f"Codex CLI {'.'.join(map(str, MINIMUM_VERSION))} ya da daha yeni bir sürüm gerekiyor.", UPDATE_CODEX)
        status = self._query(executable, "login", "status", errors=True)
        if status is None:
            return RunnerReadiness(False, "Codex'te oturum açık değil.", LOGIN)
        if "Logged in using ChatGPT" not in status:
            return RunnerReadiness(False, "Codex bir ChatGPT planı girişiyle çalışmıyor; arama API hesabına fatura yazmamak için başlatılmadı.", LOGIN)
        return RunnerReadiness(True, executable=executable)

    def _command(self, ready: RunnerReadiness, brand: str, sector: str | None, scratch: Path) -> list[str]:
        try:
            model, catalog = harden_catalog(self._query(ready.executable, "debug", "models") or "")
        except (ValueError, KeyError, IndexError, TypeError):
            raise Refused(f"Codex model listesi okunamadı; arama başlatılmadı. {UPDATE_CODEX}") from None
        path = scratch / CATALOG_FILE
        path.write_text(json.dumps(catalog), encoding="utf-8")
        state = ensure_private_dir(scratch / STATE_DIR)
        settings = overrides(path, state, self._data_dir.resolve(), research_guide())

        def probe(provider: list[str]) -> list[str]:
            return command(ready.executable, model, [*settings, *provider], scratch, "probe")

        tools = capture_tools(probe, self._environment(), scratch)
        if tools is None:
            raise Refused(f"Codex güvenlik denetimi tamamlanamadı (ayarlar kabul edilmedi); arama başlatılmadı. {UPDATE_CODEX}")
        if extra := sorted(tools - ALLOWED_TOOLS):
            raise Refused(f"Codex izin verilmeyen araçlar açıyor ({', '.join(extra[:5])}); arama başlatılmadı.")
        if missing := sorted(REQUIRED_TOOLS - tools):
            raise Refused(f"Codex gerekli araçları açmadı ({', '.join(missing[:5])}); arama başlatılmadı.")
        return command(ready.executable, model, settings, scratch, prompt_for(brand, sector))

    def _stream(self, on_event, stop) -> _Stream:
        return _Stream(on_event, stop)

    def _outcome(self, stream: _Stream, code: int, refused: list[str], cancelled: bool, expired: bool) -> ResearchOutcome:
        if ended := interrupted(refused, cancelled, expired):
            return ended
        if stream.completed:  # an error the turn recovered from does not undo it
            return ResearchOutcome("finished", "Arama tamamlandı.", stream.report[:REPORT_MAX])
        failure = (stream.failure or "").lower()
        if "401" in failure or "log in" in failure or "login" in failure:
            return ResearchOutcome("failed", f"Codex'te oturum açık değil. {LOGIN}")
        if stream.failure is None:
            log.warning("codex ended without a result event, exit code %s", code)
            return ResearchOutcome("failed", "Codex sonuç vermeden kapandı; Codex CLI'ın güncel olduğunu kontrol edin.")
        log.warning("codex reported a failed turn")
        return ResearchOutcome("failed", "Codex aramayı tamamlayamadı; biraz sonra yeniden deneyin.")

    def _cleanup(self, scratch: Path) -> None:
        shutil.rmtree(scratch / STATE_DIR, ignore_errors=True)
        (scratch / CATALOG_FILE).unlink(missing_ok=True)
