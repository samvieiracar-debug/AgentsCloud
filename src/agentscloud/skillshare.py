"""Catálogo Markdown do Skillshare derivado dos agentes TOML nativos."""

import json
from pathlib import Path
import tomllib

from .agents import Agent, ensure_not_link
from .errors import AgentsCloudError
from .install import write_atomic


DIRECTORY = Path(".skillshare/agents")
CONFIG = Path(".skillshare/config.yaml")
MARKER = b"<!-- Gerado pelo AgentsCloud a partir do TOML. -->"
EXTRAS_START = b"  # BEGIN AGENTSCLOUD CODEX EXTRAS"
EXTRAS_END = b"  # END AGENTSCLOUD CODEX EXTRAS"


def catalog_enabled(root: Path) -> bool:
    return (root / CONFIG).is_file()


def markdown_record(agent: Agent) -> tuple[Path, bytes]:
    path = DIRECTORY / Path(agent.file).with_suffix(".md")
    data = tomllib.loads(agent.content.decode("utf-8"))
    name = json.dumps(agent.name, ensure_ascii=False)
    description = json.dumps(agent.description, ensure_ascii=False)
    instructions = data["developer_instructions"].rstrip("\r\n")
    body = f"---\nname: {name}\ndescription: {description}\n---\n\n"
    return path, body.encode("utf-8") + MARKER + f"\n\n{instructions}\n".encode("utf-8")


def pending_extras_config(root: Path, agents: list[Agent]) -> tuple[Path, bytes] | None:
    config = root / CONFIG
    ensure_not_link(config)
    original = config.read_bytes()
    lines = original.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.rstrip(b"\r\n") == EXTRAS_START]
    ends = [i for i, line in enumerate(lines) if line.rstrip(b"\r\n") == EXTRAS_END]
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise AgentsCloudError("Marcadores dos Extras do AgentsCloud inválidos em .skillshare/config.yaml.")

    newline = b"\r\n" if lines[starts[0]].endswith(b"\r\n") else b"\n"
    rows = []
    for agent in sorted(agents, key=lambda item: item.file.casefold()):
        name = "codex-" + Path(agent.file).stem.lower()
        rows.extend((f"  - name: {json.dumps(name)}", "    source: Agents",
                     f"    file: {json.dumps(agent.file)}", "    targets:",
                     "      - path: .codex/agents", "        mode: merge"))
    generated = b"".join(row.encode("utf-8") + newline for row in rows)
    updated = b"".join(lines[:starts[0] + 1]) + generated + b"".join(lines[ends[0]:])
    return (CONFIG, updated) if updated != original else None


def update_catalog(root: Path, agents: list[Agent], *, check: bool = False) -> None:
    if not catalog_enabled(root):
        return
    folder = root / DIRECTORY
    ensure_not_link(folder.parent)
    ensure_not_link(folder)
    expected = {root / path: content for path, content in map(markdown_record, agents)}
    changes = {}
    for path, content in expected.items():
        ensure_not_link(path)
        current = path.read_bytes() if path.exists() else None
        if current == content:
            continue
        if current is not None and MARKER not in current:
            raise AgentsCloudError(f"O arquivo Markdown {path} já existe e é mantido manualmente.")
        changes[path] = content

    stale = []
    for path in folder.glob("*.md"):
        ensure_not_link(path)
        if path not in expected and MARKER in path.read_bytes():
            stale.append(path)

    extras_config = pending_extras_config(root, agents)
    if extras_config is not None:
        path, content = extras_config
        changes[root / path] = content

    if check:
        if changes or stale:
            raise AgentsCloudError("Catálogo do Skillshare desatualizado. Execute agentscloud index.")
        return

    folder.mkdir(parents=True, exist_ok=True)
    for path, content in changes.items():
        write_atomic(path, content)
    for path in stale:
        path.unlink()
