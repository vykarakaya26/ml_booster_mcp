import pytest

from fakes import FakeResearchRunner
from mlbooster.application.dto import RunnerReadiness
from mlbooster.domain.errors import InvalidInput
from mlbooster.infrastructure.runner_registry import RunnerRegistry


def runner(assistant, ready=True):
    made = FakeResearchRunner(RunnerReadiness(ready, None if ready else "Yok.", None if ready else "Kurun."))
    made.assistant, made.label = assistant, assistant.title()
    return made


def registry(environ=None, claude=True, codex=True):
    return RunnerRegistry([runner("claude", claude), runner("codex", codex)], environ or {})


@pytest.mark.parametrize(
    ("environ", "named", "expected"),
    [
        ({}, None, "claude"),
        ({}, "codex", "codex"),
        ({"CODEX_THREAD_ID": "1"}, None, "codex"),
        ({"CLAUDECODE": "1"}, None, "claude"),
        ({"CLAUDECODE": "1", "MLBOOSTER_ASSISTANT": "Codex"}, None, "codex"),
        ({"MLBOOSTER_ASSISTANT": "codex"}, "claude", "claude"),
    ],
)
def test_selection_follows_the_request_then_the_users_tool(environ, named, expected):
    assert registry(environ).select(named).assistant == expected


def test_the_first_ready_assistant_is_the_default_but_a_chosen_one_is_never_swapped():
    assert registry(claude=False).select(None).assistant == "codex"
    assert registry({"CLAUDECODE": "1"}, claude=False).select(None).assistant == "claude"
    assert registry(claude=False, codex=False).select(None).assistant == "claude"  # its own next step is shown


def test_unknown_assistants_are_refused_and_options_report_readiness():
    with pytest.raises(InvalidInput, match="Bilinmeyen"):
        registry().select("other")
    options = registry({"CODEX_THREAD_ID": "1"}, claude=False).options()
    assert [(o["id"], o["ready"], o["preferred"]) for o in options] == [("claude", False, False), ("codex", True, True)]
