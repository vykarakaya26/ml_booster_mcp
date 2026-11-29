import json
import tomllib

import pytest

from mlbooster.application.use_cases.clients import InstallSkills, SetupClient
from mlbooster.domain.errors import InvalidInput
from mlbooster.infrastructure import client_integration as module
from mlbooster.infrastructure.client_integration import LocalClientIntegrator, install_skills


@pytest.fixture
def command(monkeypatch):
    monkeypatch.setattr(module, "server_command", lambda: ["/opt/my env/bin/mlbooster-mcp"])


def test_every_client_gets_the_same_server(command):
    setup = SetupClient(LocalClientIntegrator())
    assert {"claude-code", "claude-desktop", "codex", "chatgpt", "antigravity", "gemini", "cursor", "vscode", "other"} == set(setup.clients())
    for client in setup.clients():
        text = setup(client)
        assert "mlbooster" in text
        if client not in ("claude-code", "chatgpt", "codex"):
            block = json.JSONDecoder().raw_decode(text[text.index("{") :])[0]
            assert next(iter(block.values()))["mlbooster"]["command"] == "/opt/my env/bin/mlbooster-mcp"
    toml = setup("codex").split("ekleyin:\n")[1].split("\n\n")[0]
    server = tomllib.loads(toml)["mcp_servers"]["mlbooster"]
    assert server["command"] == "/opt/my env/bin/mlbooster-mcp" and server["tool_timeout_sec"] >= 600
    assert "'/opt/my env/bin/mlbooster-mcp'" in setup("chatgpt")
    with pytest.raises(InvalidInput, match="Bilinmeyen"):
        setup("nope")


def test_installed_skills_do_not_depend_on_claude_code(tmp_path):
    target = tmp_path / "skills"
    out = install_skills(target)
    assert {"market-share", "sector-analysis", "share-research"} <= set(out["skills"])
    for document in target.rglob("*.md"):
        text = document.read_text(encoding="utf-8")
        assert "${CLAUDE_" not in text and "allowed-tools:" not in text, document
    for skill in out["skills"]:
        front = (target / skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
        assert f"name: {skill}" in front and "description:" in front
    assert (target / "_shared" / "bin" / "mlb").stat().st_mode & 0o111
    assert not list(target.rglob("evals"))
    assert str((target / "market-share").resolve()) in (target / "market-share" / "SKILL.md").read_text(encoding="utf-8")
    assert install_skills(target)["skills"] == out["skills"]  # a second run replaces its own folders


def test_a_users_own_folder_is_never_replaced(tmp_path):
    mine = tmp_path / "skills" / "market-share"
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("mine", encoding="utf-8")
    with pytest.raises(InvalidInput, match="market-share"):
        install_skills(tmp_path / "skills")
    assert (mine / "SKILL.md").read_text(encoding="utf-8") == "mine" and not (tmp_path / "skills" / "data-prep").exists()


def test_a_linked_folder_is_never_replaced(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".mlbooster-skill").write_text("", encoding="utf-8")
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "data-prep").symlink_to(elsewhere)
    with pytest.raises(InvalidInput, match="data-prep"):
        install_skills(tmp_path / "skills")
    assert (elsewhere / ".mlbooster-skill").exists()


def test_install_needs_exactly_one_destination(tmp_path):
    install = InstallSkills(LocalClientIntegrator())
    for args in ({}, {"client": "codex", "project": str(tmp_path)}, {"client": "cursor"}, {"project": str(tmp_path / "missing")}):
        with pytest.raises(InvalidInput):
            install(**args)
    assert install(project=str(tmp_path))["folder"] == str(tmp_path.resolve() / ".agents" / "skills")
