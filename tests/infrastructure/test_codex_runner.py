import json
import stat
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from mlbooster.application.dto import ResearchEvent, RunnerReadiness
from mlbooster.infrastructure import codex_runner as module
from mlbooster.infrastructure.codex_runner import (
    ALLOWED_TOOLS,
    CodexRunner,
    command,
    harden_catalog,
    overrides,
    tool_surface,
)
from mlbooster.infrastructure.research_runner import child_environment

SAFE = set(ALLOWED_TOOLS)
CATALOG = {"models": [
    {"slug": "new", "visibility": "list", "tool_mode": "code_mode_only", "multi_agent_version": "v2", "shell_type": "unified_exec", "apply_patch_tool_type": "freeform", "use_responses_lite": True},
    {"slug": "plain", "visibility": "list", "tool_mode": None, "shell_type": "unified_exec", "use_responses_lite": False},
]}  # fmt: skip


def mcp(tool, server="mlbooster", status="completed", phase="item.completed", **extra):
    return {"type": phase, "item": {"id": f"{tool}-{status}", "type": "mcp_tool_call", "server": server, "tool": tool, "status": status, **extra}}


RUN = [
    {"type": "thread.started", "thread_id": "t"},
    {"type": "item.completed", "item": {"id": "w1", "type": "web_search", "action": {"type": "search"}}},
    {"type": "item.completed", "item": {"id": "w2", "type": "web_search", "action": {"type": "open_page"}}},
    mcp("record_share_evidence"),
    mcp("record_share_evidence", status="failed"),
    {"type": "item.completed", "item": {"id": "m", "type": "agent_message", "text": "Rapor"}},
    {"type": "turn.completed"},
]


def fake_codex(tmp_path: Path, events=(), version="codex-cli 0.172.0", login="Logged in using ChatGPT", login_code=0, sleep=0) -> str:
    """A stand-in `codex`: answers the local checks and, for `exec`, records the call and prints the events."""
    script = tmp_path / "codex"
    script.write_text(
        f"#!{sys.executable}\nimport json, os, sys, time\n"
        "a = sys.argv[1:]\n"
        f"if a == ['--version']: print({version!r}); sys.exit(0)\n"
        f"if a[:2] == ['login', 'status']: print({login!r}, file=sys.stderr); sys.exit({login_code})\n"
        f"if a[:2] == ['debug', 'models']: print({json.dumps(CATALOG)!r}); sys.exit(0)\n"
        f"json.dump({{'argv': a, 'env': dict(os.environ)}}, open({str(tmp_path / 'call.json')!r}, 'w'))\n"
        f"for e in {list(events)!r}:\n    print(json.dumps(e), flush=True)\ntime.sleep({sleep})\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


@pytest.fixture
def run(tmp_path, monkeypatch):
    def go(events, surface=SAFE, sleep=0):
        exe = fake_codex(tmp_path, events, sleep=sleep)
        runner = CodexRunner(tmp_path / "data")
        monkeypatch.setattr(runner, "readiness", lambda: RunnerReadiness(True, executable=exe))
        monkeypatch.setattr(module, "capture_tools", lambda *a, **k: surface)
        seen: list[str] = []

        def on_event(event: ResearchEvent):
            seen.append(event.kind)

        return runner.run("Migros", "perakende", on_event, threading.Event()), seen

    return go


def test_a_run_uses_the_hardened_settings_and_counts_events(run, tmp_path, monkeypatch):
    for name in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "CODEX_EXEC_SERVER_URL", "EVDS_API_KEY"):
        monkeypatch.setenv(name, "secret-value")
    outcome, seen = run(RUN)
    call = json.loads((tmp_path / "call.json").read_text(encoding="utf-8"))
    argv = call["argv"]
    assert outcome.status == "finished" and outcome.report == "Rapor"
    assert seen == ["started", "search", "page", "record", "refused"]
    assert "secret-value" not in call["env"].values()
    assert {"--ignore-user-config", "--ignore-rules", "--strict-config", "--ephemeral"} <= set(argv)
    assert "features.shell_tool=false" in argv and 'approval_policy="never"' in argv and "agents.enabled=false" in argv
    assert not [a for a in argv if "dangerously" in a or a == "--sandbox"]  # --sandbox would replace the profile
    assert argv[argv.index("--model") + 1] == "plain"
    assert not (tmp_path / "data" / "research" / module.CATALOG_FILE).exists()
    assert not (tmp_path / "data" / "research" / module.STATE_DIR).exists()


@pytest.mark.parametrize(
    ("surface", "needle"),
    [
        (SAFE | {"exec_command"}, "izin verilmeyen araçlar"),
        (SAFE | {"collaboration.spawn_agent"}, "izin verilmeyen araçlar"),
        (SAFE | {"mcp__other.read"}, "izin verilmeyen araçlar"),
        (SAFE - {"web_search"}, "gerekli araçları"),
        (None, "güvenlik denetimi"),
    ],
)
def test_the_search_does_not_start_unless_the_tool_surface_is_proven(run, tmp_path, surface, needle):
    outcome, seen = run(RUN, surface=surface)
    assert outcome.status == "failed" and needle in outcome.message
    assert seen == [] and not (tmp_path / "call.json").exists()


@pytest.mark.parametrize(
    "event",
    [
        {"type": "item.started", "item": {"id": "c", "type": "command_execution", "command": "id"}},
        {"type": "item.completed", "item": {"id": "f", "type": "file_change"}},
        {"type": "item.started", "item": {"id": "a", "type": "collab_tool_call"}},
        {"type": "item.started", "item": {"id": "u", "type": "something_new"}},
        mcp("read_file", server="other", phase="item.started"),
        mcp("fetch_series", phase="item.started"),
    ],
)
def test_a_child_that_leaves_the_rules_is_stopped_and_nothing_after_counts(run, event):
    outcome, seen = run([RUN[0], event, *RUN[1:]], sleep=20)
    assert outcome.status == "failed" and "izin verilmeyen" in outcome.message
    assert seen == ["started"]


def test_tool_calls_are_capped(run, monkeypatch):
    monkeypatch.setattr(module, "MAX_TOOL_CALLS", 1)
    outcome, _ = run(RUN, sleep=20)
    assert outcome.status == "failed" and "sınırına" in outcome.message


@pytest.mark.parametrize(
    ("events", "needle"),
    [
        ([{"type": "turn.failed", "error": {"message": "401 Unauthorized"}}], "oturum"),
        ([{"type": "turn.failed", "error": {"message": "boom"}}], "tamamlayamadı"),
        ([], "sonuç vermeden"),
    ],
)
def test_failures_say_what_happened(run, events, needle):
    outcome, _ = run(events)
    assert outcome.status == "failed" and needle in outcome.message


@pytest.mark.parametrize(
    ("kwargs", "needle"),
    [
        ({"version": "codex-cli 0.150.0"}, "yeni bir sürüm"),
        ({"login": "Not logged in", "login_code": 1}, "oturum açık değil"),
        ({"login": "Logged in using an API key - sk-***"}, "API hesabına"),
        ({"login": "API key configured - sk-***"}, "API hesabına"),
    ],
)
def test_readiness_needs_a_current_version_and_a_chatgpt_login(tmp_path, monkeypatch, kwargs, needle):
    exe = fake_codex(tmp_path, **kwargs)
    monkeypatch.setattr(module, "find_executable", lambda *_: exe)
    ready = CodexRunner(tmp_path / "data").readiness()
    assert not ready.ready and needle in f"{ready.reason} {ready.next_step}"


def test_readiness_is_ready_with_a_chatgpt_login(tmp_path, monkeypatch):
    exe = fake_codex(tmp_path)
    monkeypatch.setattr(module, "find_executable", lambda *_: exe)
    assert CodexRunner(tmp_path / "data").readiness().ready


def test_every_model_in_the_catalog_is_hardened():
    model, text = harden_catalog(json.dumps(CATALOG))
    hardened = json.loads(text) if isinstance(text, str) else text
    assert model == "plain"
    for entry in hardened["models"]:
        assert entry["shell_type"] == "disabled" and entry["tool_mode"] == "direct"
        assert entry["apply_patch_tool_type"] is None and entry["multi_agent_version"] is None


def test_namespaced_and_hosted_tools_are_all_seen():
    body = {
        "tools": [{"type": "web_search"}],
        "input": [{"type": "additional_tools", "tools": [
            {"type": "namespace", "name": "functions", "tools": [{"type": "custom", "name": "exec"}]},
            {"type": "namespace", "name": "mcp__mlbooster", "tools": [{"type": "function", "name": "evidence_policy"}]},
            {"type": "namespace", "name": "empty"},
        ]}],
    }  # fmt: skip
    assert tool_surface(body) == {"web_search", "exec", "mcp__mlbooster.evidence_policy", "empty.*"}


def test_the_capture_server_reads_only_its_own_secret_path(tmp_path, monkeypatch):
    def fake_run(argv, **_):
        url = next(a for a in argv if a.startswith("model_providers.mlbprobe")).split('base_url="')[1].split('"')[0]
        port = url.split(":")[2].split("/")[0]
        for target, body in ((f"http://127.0.0.1:{port}/v1/responses", {"tools": []}), (f"{url}/responses", {"tools": [{"type": "web_search"}]})):
            try:
                urllib.request.urlopen(urllib.request.Request(target, data=json.dumps(body).encode(), method="POST"), timeout=5)
            except OSError:
                pass

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    assert module.capture_tools(lambda provider: ["codex", *provider], {}, tmp_path) == {"web_search"}


def test_a_hostile_name_stays_one_argument():
    name = 'x"; rm -rf ~ --dangerously-bypass-approvals-and-sandbox'
    settings = overrides(Path("/c.json"), Path("/s"), Path("/d"), "guide")
    args = command("codex", "m", settings, Path("/w"), name)
    assert args[-2:] == ["--", name]
    assert "CODEX_HOME" in child_environment({"CODEX_HOME": "/h"}, Path("/d"))
