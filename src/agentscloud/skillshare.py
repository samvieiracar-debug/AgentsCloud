"""Catálogo Markdown do Skillshare derivado dos agentes TOML nativos."""

import json
from pathlib import Path
import tomllib

from .agents import Agent, ensure_not_link
from .errors import AgentsCloudError
from .install import write_atomic


DIRECTORY = Path(".skillshare/agents")
MARKER = b"<!-- Gerado pelo AgentsCloud a partir do TOML. -->"


def catalog_enabled(root: Path) -> bool:
    return (root / ".skillshare/config.yaml").is_file()


def markdown_record(agent: Agent) -> tuple[Path, bytes]:
    path = DIRECTORY / Path(agent.file).with_suffix(".md")
    data = tomllib.loads(agent.content.decode("utf-8"))
    name = json.dumps(agent.name, ensure_ascii=False)
    description = json.dumps(agent.description, ensure_ascii=False)
    instructions = data["developer_instructions"].rstrip("\r\n")
    body = f"---\nname: {name}\ndescription: {description}\n---\n\n"
    return path, body.encode("utf-8") + MARKER + f"\n\n{instructions}\n".encode("utf-8")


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

    if check:
        if changes or stale:
            raise AgentsCloudError("Catálogo Markdown do Skillshare desatualizado. Execute agentscloud index.")
        return

    folder.mkdir(parents=True, exist_ok=True)
    for path, content in changes.items():
        write_atomic(path, content)
    for path in stale:
        path.unlink()
