import json
import tomllib
import zipfile

import pytest

from mlbooster.application.use_cases.clients import InstallSkills, SetupClient
from mlbooster.application.use_cases.skills import SkillLibrary
from mlbooster.domain.errors import InvalidInput
from mlbooster.infrastructure import client_integration as module
from mlbooster.infrastructure.client_integration import LocalClientIntegrator, install_skills, package_skills
from mlbooster.infrastructure.skill_library import PackagedSkills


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
    for args in ({}, {"client": "codex", "project": str(tmp_path)}, {"client": "chatgpt"}, {"project": str(tmp_path / "missing")}):
        with pytest.raises(InvalidInput):
            install(**args)
    assert install(project=str(tmp_path))["folder"] == str(tmp_path.resolve() / ".agents" / "skills")


def test_every_client_has_a_way_to_get_the_skills(command):
    folders = {"claude-code", "codex", "gemini", "antigravity", "cursor", "vscode"}
    assert set(LocalClientIntegrator().skill_targets()) == folders
    setup = SetupClient(LocalClientIntegrator())
    for client in setup.clients():
        text = setup(client)
        way = f"skills install --client {client}" if client in folders else "skills package"
        assert way in text, client


def test_skill_packages_have_the_folder_on_top_and_short_descriptions(tmp_path):
    library = SkillLibrary(PackagedSkills())
    result = package_skills(library.all(), tmp_path / "out")
    assert len(result["files"]) == len(library.all()) >= 7
    for skill in library.all():
        assert len(skill.description) <= 200 and len(skill.name) <= 64, skill.name  # upload limits of chat apps
        with zipfile.ZipFile(tmp_path / "out" / f"{skill.name}.zip") as archive:
            assert archive.namelist()[0] == f"{skill.name}/SKILL.md"
            assert all(n.startswith(f"{skill.name}/") and ".." not in n for n in archive.namelist())
            assert archive.read(f"{skill.name}/SKILL.md").decode("utf-8") == skill.files["SKILL.md"]
    first = (tmp_path / "out" / "market-share.zip").read_bytes()
    package_skills(library.all(), tmp_path / "out")  # its own archives are replaced, with the same bytes
    assert (tmp_path / "out" / "market-share.zip").read_bytes() == first


def test_packaging_never_overwrites_a_users_file(tmp_path):
    (tmp_path / "data-prep.zip").write_bytes(b"mine")
    with pytest.raises(InvalidInput, match="data-prep.zip"):
        package_skills(SkillLibrary(PackagedSkills()).all(), tmp_path)
    assert (tmp_path / "data-prep.zip").read_bytes() == b"mine" and not (tmp_path / "market-share.zip").exists()
