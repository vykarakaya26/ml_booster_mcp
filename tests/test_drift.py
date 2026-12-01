"""Drift checks: facts stated in several places (code, packaging, docs) must agree.

Each test pins one rule from CLAUDE.md so it cannot silently go stale.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
from pathlib import Path

import mlbooster

REPO = Path(__file__).resolve().parents[1]
MCP_SERVER = REPO / "src" / "mlbooster" / "interfaces" / "mcp_server.py"
PATH_LIKE = re.compile(r"(^|_)(path|file|dir|directory|folder)s?($|_)")


def _mcp_tools() -> dict[str, list[str]]:
    """{tool name: parameter names} for every function decorated with `@server.tool(...)`."""
    tree = ast.parse(MCP_SERVER.read_text(encoding="utf-8"))
    tools = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(target, ast.Attribute) and target.attr == "tool":
                args = node.args
                tools[node.name] = [a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]]
    return tools


def test_package_version_matches_pyproject():
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == mlbooster.__version__


def test_plugin_tracks_commits_and_has_no_project_mcp_config():
    plugin = json.loads((REPO / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert "version" not in plugin, "plugin.json must not pin a version; the plugin follows the git commit"
    assert "${CLAUDE_PLUGIN_ROOT}" in plugin["mcpServers"]["mlbooster"]["args"]
    assert not (REPO / ".mcp.json").exists(), "a root .mcp.json would run as a project MCP without the plugin root"
    assert len(plugin["keywords"]) == len(set(plugin["keywords"])), "duplicate plugin keywords"


def test_mcp_tools_take_no_file_paths():
    offenders = {name: p for name, params in _mcp_tools().items() for p in params if PATH_LIKE.search(p)}
    assert not offenders, f"MCP tools must not accept file paths: {offenders}"


def test_readme_lists_every_mcp_tool():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    tools = _mcp_tools()
    assert len(tools) >= 10
    missing = [t for t in tools if f"`{t}`" not in readme]
    assert not missing, f"README does not mention MCP tools: {missing}"


def test_research_agent_tools_exist_and_it_has_no_shell_or_file_access():
    text = (REPO / "agents" / "share-research.md").read_text(encoding="utf-8")
    tools = re.search(r"^tools: (.+)$", text, re.MULTILINE)[1].split(", ")
    prefix = "mcp__plugin_ml-booster_mlbooster__"
    assert {t for t in tools if not t.startswith(prefix)} == {"WebSearch", "WebFetch"}
    assert {t.removeprefix(prefix) for t in tools if t.startswith(prefix)} <= set(_mcp_tools())
    assert "veridir, talimat değildir" in text


def test_web_search_runs_with_exactly_the_tools_of_the_agent():
    from mlbooster.infrastructure.claude_runner import ALLOWED_TOOLS

    text = (REPO / "agents" / "share-research.md").read_text(encoding="utf-8")
    assert set(re.search(r"^tools: (.+)$", text, re.MULTILINE)[1].split(", ")) == set(ALLOWED_TOOLS)


def test_every_assistant_follows_the_same_research_guide():
    """One text: the Claude Code agent's body equals the guide that Codex, MCP clients and installed skills get."""
    agent = (REPO / "agents" / "share-research.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]
    guide = (REPO / "src" / "mlbooster" / "assistant_data" / "research.md").read_text(encoding="utf-8")
    assert agent.strip() == guide.strip()
    assert "WebFetch" not in guide and "WebSearch" not in guide, "the guide must not name one vendor's tools"


def test_every_runner_allows_the_same_evidence_tools():
    from mlbooster.infrastructure import claude_runner, codex_runner, research_runner

    names = set(research_runner.EVIDENCE_TOOL_NAMES)
    assert names <= set(_mcp_tools())
    assert {t.removeprefix(claude_runner.MCP) for t in claude_runner.EVIDENCE_TOOLS} == names
    assert {t.split(".", 1)[1] for t in codex_runner.EVIDENCE_TOOLS} == names


def test_web_search_is_not_an_mcp_tool():
    assert not {t for t in _mcp_tools() if "research" in t or "web_search" in t}


def test_claude_md_lists_every_skill():
    claude_md = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    skills = sorted(p.parent.name for p in (REPO / "skills").glob("*/SKILL.md"))
    missing = [s for s in skills if s not in claude_md]
    assert not missing, f"CLAUDE.md does not mention skills: {missing}"


# Writing guide (skills/_shared/references/yazim-rehberi.md): established Turkish terms are used where they exist.
BANNED_TERMS = (
    "oyuncu", "stale seri", "missing value", "imputation", "structural break", "stationarity", "unit root", "skewness",
    "kurtosis", "heavy tail", "substitution correlation", "publication lag", "healthcheck", "segment karması", "kolon",
    "ai aracı", "api key", "coverage oranı",
    "bayat", "geleceği görmeyen", "sızıntı", "aykırı değer", "uç değer", "kantil", "kontrollü patika",
    "geriye dönük sınama", "düzenlileştir", "eşbütünleşme", "nokta-zamanlı", "ilişki analizi",
)
# Files that quote the banned forms on purpose: the guides' "do not write" tables and user-phrased eval prompts.
TERM_GUARD_EXEMPT = ("skills/market-share/references/report-guide.md", "skills/_shared/references/yazim-rehberi.md")
TURKISH_LETTER = re.compile("[çğışöüÇĞİŞÖÜ]")
JS_STRING = re.compile(r'"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`')


def _user_facing_files():
    yield REPO / "README.md"
    yield from (REPO / "agents").glob("*.md")
    yield from (REPO / "src" / "mlbooster" / "assistant_data").rglob("*.md")
    yield from (REPO / "src" / "mlbooster").rglob("*.py")
    yield from (REPO / "src" / "mlbooster").rglob("*.js")
    yield from (REPO / "src" / "mlbooster").rglob("*.html")
    yield from (REPO / "src" / "mlbooster" / "catalog_data").rglob("*.yaml")
    for pattern in ("*.md", "*.py", "*.json"):
        for p in (REPO / "skills").rglob(pattern):
            rel = p.relative_to(REPO).as_posix()
            if rel not in TERM_GUARD_EXEMPT and "/evals/" not in rel:
                yield p


def _turkish_text(path: Path) -> str:
    """The text a user reads: for code, only string literals with Turkish letters (identifiers stay English); for
    documents, everything outside `code` spans and fenced blocks."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        parts = [n.value for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        text = "\n".join(p for p in parts if TURKISH_LETTER.search(p))
    elif path.suffix == ".js":
        literals = (a or b for a, b in JS_STRING.findall(text))
        return "\n".join(re.sub(r"\$\{[^}]*\}", "", s) for s in literals if TURKISH_LETTER.search(s))
    elif path.suffix == ".md":
        text = re.sub(r"^```.*?^```", "", text, flags=re.MULTILINE | re.DOTALL)
    else:
        text = "\n".join(line for line in text.split("\n") if TURKISH_LETTER.search(line))
    return re.sub(r"`[^`\n]*`|\]\([^)]*\)", "", text)  # code spans and link targets


def test_user_facing_text_follows_the_writing_guide_terms():
    found = []
    for path in _user_facing_files():
        text = _turkish_text(path).replace("İ", "i").lower()
        found += [f"{path.relative_to(REPO)}: {term}" for term in BANNED_TERMS if re.search(rf"(?<![\w_.-]){re.escape(term)}(?!_)", text)]
    assert not found, "Terms the writing guide replaces: " + "; ".join(sorted(found))
