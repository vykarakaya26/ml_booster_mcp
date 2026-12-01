"""Configuration text for MCP clients, and the skill installer for clients that read the Agent Skills format.

Paths and keys were checked against the vendors' documentation: Codex, Antigravity, ChatGPT Secure MCP Tunnel and the
Claude Code plugin command on 2026-12-01, Gemini CLI in November 2026. Cursor, VS Code and Claude Desktop use their
long-standing stdio formats. Skill folders and ZIP upload (2026-12-01): cursor.com/docs/skills,
code.visualstudio.com/docs/agents/reference/agent-skills-reference, claude.com/docs/skills/how-to and the ChatGPT help
article "Skills in ChatGPT"."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import sys
import zipfile
from importlib import resources
from pathlib import Path

from mlbooster.application.dto import Skill
from mlbooster.domain.errors import InvalidInput
from mlbooster.infrastructure.research_runner import research_guide

REPOSITORY = "git+https://github.com/vykarakaya26/ml_booster_mcp.git"
TOOL_TIMEOUT_SECONDS = 600  # the first brand analysis reads the sources and can take minutes
MARKER = ".mlbooster-skill"  # only folders carrying it are ever replaced
SKILL_DIR_VARIABLE = "${CLAUDE_SKILL_DIR}"
SHARE_RESEARCH = "share-research"
# user folder of each client, relative to the home directory
SKILL_FOLDERS = {
    "claude-code": ".claude/skills", "codex": ".agents/skills", "gemini": ".agents/skills",
    "antigravity": ".gemini/config/skills", "cursor": ".agents/skills", "vscode": ".copilot/skills",
}  # fmt: skip
ARCHIVE_MARK = b"mlbooster-skill"  # ZIP comment: only archives carrying it are ever overwritten
ARCHIVE_DATE = (2026, 1, 1, 0, 0, 0)  # fixed, so the same guides give the same bytes


def _persistent(program: str) -> str | None:
    """The program next to this interpreter, unless this is a throwaway `uvx` environment that may be pruned."""
    path = Path(sys.executable).parent / (f"{program}.exe" if sys.platform == "win32" else program)
    cache = {"uv", "archive-v0", "builds-v0"}
    if path.is_file() and not (cache & set(path.parts) and "tools" not in path.parts):
        return str(path)
    return None


def server_command() -> list[str]:
    """An absolute command where possible: desktop apps do not read the shell's PATH."""
    if local := _persistent("mlbooster-mcp"):
        return [local]
    return [shutil.which("uvx") or "uvx", "--quiet", "--from", REPOSITORY, "mlbooster-mcp"]


def _json_block(root: str, entry: dict) -> str:
    return json.dumps({root: {"mlbooster": entry}}, indent=2, ensure_ascii=False)


def _toml_block(command: list[str]) -> str:
    quote = lambda value: json.dumps(value, ensure_ascii=False)  # noqa: E731  (a JSON string or list is valid TOML)
    return "\n".join([
        "[mcp_servers.mlbooster]", f"command = {quote(command[0])}", f"args = {quote(command[1:])}",
        "startup_timeout_sec = 60", f"tool_timeout_sec = {TOOL_TIMEOUT_SECONDS}",
    ])  # fmt: skip


def _instructions() -> dict[str, str]:
    command = server_command()
    line = shlex.join(command)
    stdio = {"command": command[0], "args": command[1:]}
    return {
        "claude-code": (
            "Claude Code (önerilen: MCP sunucusu, skill'ler ve share-research agent'ı birlikte):\n"
            "  claude plugin install ml-booster --marketplace vykarakaya26/ml_booster_mcp\n"
            f"Yalnızca MCP sunucusu:\n  claude mcp add mlbooster -- {line}\n"
            "Plugin kullanmıyorsanız skill'ler: mlbooster skills install --client claude-code"
        ),
        "claude-desktop": (
            "Claude Desktop → Settings → Developer → Edit Config (claude_desktop_config.json), ardından uygulamayı yeniden başlatın:\n"
            + _json_block("mcpServers", stdio)
            + "\n\nSkill'ler: mlbooster skills package komutu ZIP dosyalarını hazırlar; Claude'da Customize → Skills "
            "bölümünden yükleyip açın."
        ),
        "codex": (
            "Codex CLI, IDE eklentisi ve ChatGPT masaüstü uygulamasındaki Codex aynı ~/.codex/config.toml dosyasını okur. Dosyaya ekleyin:\n"
            f"{_toml_block(command)}\n\nSkill'ler: mlbooster skills install --client codex\n"
            "Web araması: mlbooster brand \"<ad>\" --web-search --ai codex (ChatGPT girişi: codex login)"
        ),
        "chatgpt": (
            "ChatGPT web yalnızca uzak MCP sunucularına bağlanır; bilgisayarınızdaki sunucu OpenAI Secure MCP Tunnel ile açılır "
            "(internete port açılmaz). Önkoşul: platform.openai.com üzerinde bir tunnel_id ve tunnel-client için bir runtime API anahtarı.\n"
            "  brew install openai/tools/tunnel-client\n"
            "  export CONTROL_PLANE_API_KEY=<runtime API anahtarı>\n"
            f"  tunnel-client init --sample sample_mcp_stdio_local --profile mlbooster --tunnel-id <tunnel_id> --mcp-command {shlex.quote(line)}\n"
            "  tunnel-client doctor --profile mlbooster --explain\n"
            "  tunnel-client run --profile mlbooster\n"
            "Sonra chatgpt.com/plugins → + → Add custom MCP server → Tunnel. Sınırlar: yalnızca web; tam MCP Business, Enterprise ve "
            "Edu planlarında, Pro'da yalnızca okuma araçları; tek istek 120 saniyeyi aşamaz (ilk marka analizi aşabilir: önce "
            "`mlbooster brand \"<ad>\"` ile önbelleği doldurun). Masaüstünde yerel sunucu için `codex` yapılandırmasını kullanın.\n"
            "Skill'ler: mlbooster skills package komutu ZIP dosyalarını hazırlar; ChatGPT'de Skills → Add → Upload from your "
            "computer ile yükleyin (uygun Business, Enterprise, Healthcare ve Edu planları; çalışma alanı ayarına bağlıdır)."
        ),
        "antigravity": (
            "Antigravity (uygulama, CLI, IDE): ~/.gemini/config/mcp_config.json (ya da proje için .agents/mcp_config.json):\n"
            + _json_block("mcpServers", stdio | {"timeoutSeconds": TOOL_TIMEOUT_SECONDS})
            + "\n\nSkill'ler: mlbooster skills install --client antigravity"
        ),
        "gemini": (
            "Gemini CLI (kurumsal lisans ya da ücretli API anahtarı ile; bireysel kullanım Antigravity'ye taşındı): ~/.gemini/settings.json:\n"
            + _json_block("mcpServers", stdio | {"timeout": TOOL_TIMEOUT_SECONDS * 1000})
            + "\n\nSkill'ler: mlbooster skills install --client gemini"
        ),
        "cursor": (
            "Cursor: ~/.cursor/mcp.json:\n" + _json_block("mcpServers", stdio)
            + "\n\nSkill'ler: mlbooster skills install --client cursor"
        ),
        "vscode": (
            "VS Code: proje içinde .vscode/mcp.json:\n" + _json_block("servers", {"type": "stdio"} | stdio)
            + "\n\nSkill'ler: mlbooster skills install --client vscode"
        ),
        "other": (
            "stdio transport destekleyen her MCP istemcisi aynı sunucuyu çalıştırır:\n"
            + _json_block("mcpServers", stdio)
            + "\n\nSkill'ler: Agent Skills okuyan araçta mlbooster skills install --project <klasör>, ZIP yükleyen araçta "
            "mlbooster skills package. Kurulum yapmadan her istemci yönergeleri get_skill aracıyla okur."
        ),
    }


def skills_source() -> Path:
    """The packaged copy (wheel), else the repository's own `skills/` folder (editable install, plugin checkout)."""
    packaged = Path(str(resources.files("mlbooster"))) / "skills_data"
    if (packaged / "_shared").is_dir():
        return packaged
    checkout = Path(__file__).resolve().parents[3] / "skills"
    if (checkout / "_shared").is_dir():
        return checkout
    raise InvalidInput("Skill dosyaları bu kurulumda bulunamadı; paketi yeniden kurun")


def portable_skill(text: str, folder: Path) -> str:
    """Resolves the Claude Code variable to the installed folder and drops the Claude Code permission list."""
    text = re.sub(r"^allowed-tools:\n(?:[ \t]+-.*\n)+", "", text, count=1, flags=re.MULTILINE)
    return text.replace(SKILL_DIR_VARIABLE, folder.as_posix())


def research_skill() -> str:
    return (
        "---\n"
        f"name: {SHARE_RESEARCH}\n"
        "description: Marka için web'de yayımlanmış pazar payı bulgularını arar, doğrular ve mlbooster araçlarıyla "
        "kaydeder. Yalnızca kullanıcı yayımlanmış bulgu istediğinde kullanın; pay hesaplamaz.\n"
        "---\n\n" + research_guide()
    )


def _replaceable(folder: Path) -> bool:
    if folder.is_symlink():
        return False
    return not folder.exists() or (folder / MARKER).is_file()


def install_skills(target: Path, source: Path | None = None) -> dict:
    """Copies every skill and the shared library into `target`. A folder this installer did not create is left alone
    and the install stops before writing anything."""
    source = source or skills_source()
    names = sorted(p.name for p in source.iterdir() if p.is_dir() and (p.name == "_shared" or (p / "SKILL.md").is_file()))
    foreign = [name for name in (*names, SHARE_RESEARCH) if not _replaceable(target / name)]
    if foreign:
        raise InvalidInput(f"{target} içinde aynı adlı, bu araca ait olmayan klasörler var: {', '.join(foreign)}. Taşıyıp yeniden deneyin.")
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        folder = target / name
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(source / name, folder, ignore=shutil.ignore_patterns("evals", "__pycache__"))
        for document in folder.rglob("*.md"):
            document.write_text(portable_skill(document.read_text(encoding="utf-8"), folder.resolve()), encoding="utf-8")
        (folder / MARKER).write_text("", encoding="utf-8")
    wrapper = target / "_shared" / "bin" / "mlb"
    if cli := _persistent("mlbooster"):
        wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(cli)} "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    research = target / SHARE_RESEARCH
    research.mkdir(exist_ok=True)
    (research / "SKILL.md").write_text(research_skill(), encoding="utf-8")
    (research / MARKER).write_text("", encoding="utf-8")
    return {"folder": str(target), "skills": sorted([*(n for n in names if n != "_shared"), SHARE_RESEARCH])}


def _own_archive(path: Path) -> bool:
    if path.is_symlink():
        return False
    if not path.exists():
        return True
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.comment == ARCHIVE_MARK
    except (OSError, zipfile.BadZipFile):
        return False


def package_skills(skills: list[Skill], target: Path) -> dict:
    """One ZIP per guide with the skill folder at its top level, for apps that take uploaded skills. A file this
    function did not create is left alone and nothing is written."""
    if target.exists() and not target.is_dir():
        raise InvalidInput(f"{target} bir klasör değil")
    paths = {skill.name: target / f"{skill.name}.zip" for skill in skills}
    foreign = [path.name for path in paths.values() if not _own_archive(path)]
    if foreign:
        raise InvalidInput(f"{target} içinde aynı adlı, bu araca ait olmayan dosyalar var: {', '.join(foreign)}. Taşıyıp yeniden deneyin.")
    target.mkdir(parents=True, exist_ok=True)
    for skill in skills:
        with zipfile.ZipFile(paths[skill.name], "w") as archive:
            archive.comment = ARCHIVE_MARK
            for name, text in skill.files.items():
                entry = zipfile.ZipInfo(f"{skill.name}/{name}", ARCHIVE_DATE)
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = 0o644 << 16
                archive.writestr(entry, text.encode("utf-8"))
    return {"folder": str(target.resolve()), "files": sorted(path.name for path in paths.values())}


class LocalClientIntegrator:
    def clients(self) -> list[str]:
        return list(_instructions())

    def instructions(self, client: str) -> str:
        return _instructions()[client]

    def skill_targets(self) -> list[str]:
        return list(SKILL_FOLDERS)

    def package_skills(self, skills: list[Skill], folder: str) -> dict:
        return package_skills(skills, Path(folder).expanduser())

    def install_skills(self, client: str | None, project: str | None) -> dict:
        if client is not None:
            return install_skills(Path.home() / SKILL_FOLDERS[client])
        root = Path(project).expanduser()
        if not root.is_dir():
            raise InvalidInput("Proje klasörü bulunamadı")
        return install_skills(root.resolve() / ".agents" / "skills")
