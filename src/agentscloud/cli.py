"""Comandos de catálogo, sincronização e contribuição."""

from pathlib import Path
import sys

from .arguments import build_parser
from .prepared import PreparedCheckout
from .agents import conflicts, read_agent
from .catalog import Bundle, load_bundle, read_readme, serialize_catalog, updated_readme, valid_category, valid_maintainer
from .errors import AgentsCloudError, Cancelled
from .git import Repository
from .install import codex_home, install_agents, personal_folder, scan_personal, write_atomic
from .ui import TerminalUI
from .recovery import handle_pending, publish_exact
from .processes import sanitize
from .skillshare import catalog_enabled, markdown_record, pending_extras_config, update_catalog


def assert_index(root: Path, bundle: Bundle) -> None:
    current = read_readme(root)
    if updated_readme(current, bundle) != current:
        raise AgentsCloudError("Índice README desatualizado. Execute agentscloud index e registre a alteração no Git.")


def update(root: Path, ui: TerminalUI, prepared: PreparedCheckout | None = None) -> None:
    repo = Repository(root)
    if prepared:
        prepared.check_local(repo)
    initial_head = repo.head()
    upstream = repo.fetch_upstream()
    if prepared:
        prepared.check_upstream(repo, upstream)
    local = load_bundle(root)
    remote = repo.remote_bundle(upstream)
    assert_index(root, local)
    ui.emit(f"Remoto consultado: {upstream.remote}, {upstream.branch_ref} ({upstream.commit[:12]}).")
    ui.emit("Agentes disponíveis no remoto:")
    local_by_file = {item.file: item for item in local.agents}
    for agent in remote.agents:
        old = local_by_file.get(agent.file)
        state = "novo" if old is None else ("alterado" if old.content != agent.content else "já disponível")
        ui.emit(f"  {agent.name} | {agent.file} | {remote.categories[agent.file]} | {state}")
    for filename in sorted(set(local_by_file) - set(remote.categories)):
        ui.emit(f"  Removido do catálogo remoto: {filename} (a instalação pessoal será preservada).")
    if initial_head != upstream.commit:
        if repo.is_ancestor(upstream.commit, initial_head):
            ui.emit("O checkout contém commits locais ainda não publicados; a instalação usará esse catálogo local.")
        elif repo.is_ancestor(initial_head, upstream.commit):
            if not ui.confirm("Deseja atualizar o repositório local por fast-forward?"):
                ui.emit("Atualização recusada. Checkout e agentes pessoais preservados.")
                return
            repo.fast_forward(upstream, initial_head)
            local = load_bundle(root)
            assert_index(root, local)
            ui.emit(f"Repositório atualizado para {repo.head()[:12]}.")
        else:
            raise AgentsCloudError("Há divergência com o upstream. Resolva o histórico manualmente; nenhum merge foi feito.")
    else:
        ui.emit("Repositório já está atualizado.")
    destination = codex_home()
    folder = personal_folder(destination)
    if not ui.confirm(f"Deseja instalar {len(local.agents)} agente(s) em {folder}?"):
        ui.emit("Instalação recusada.")
        return
    if prepared:
        prepared.check_upstream(repo, repo.fetch_upstream())
    stats = install_agents(local.agents, destination, ui.confirm, ui.emit)
    ui.emit(f"Instalação concluída: {stats['installed']} instalado(s), "
            f"{stats['unchanged']} idêntico(s), {stats['skipped']} preservado(s) por escolha.")


def upload(root: Path, ui: TerminalUI, prepared: PreparedCheckout | None = None) -> None:
    repo = Repository(root)
    if prepared:
        prepared.check_local(repo)
    initial_head = repo.head()
    upstream = repo.fetch_upstream()
    if prepared:
        prepared.check_upstream(repo, upstream)
    target = repo.push_target(upstream)
    target_tip = repo.fetch_target(target)
    local = load_bundle(root)
    remote = repo.remote_bundle(upstream)
    assert_index(root, local)
    if handle_pending(repo, ui, upstream, target, initial_head, target_tip):
        return
    update_catalog(root, local.agents, check=True)
    if initial_head != upstream.commit:
        raise AgentsCloudError("O upstream difere do HEAD. Execute update ou reconcilie o histórico antes de uma nova contribuição.")
    source_root = codex_home()
    if ui.confirm("Deseja fazer um scan automático dos agentes pessoais?"):
        scan = scan_personal(source_root, local.agents + remote.agents)
        for message in scan.skipped:
            ui.emit(message)
        if not scan.candidates:
            ui.emit("Nenhum agente novo disponível para upload.")
            return
        filename = ui.select("Escolha um agente para enviar:", [
            (f"{a.name} ({a.file}) — {a.description}", a.file) for a in scan.candidates
        ])
        source = personal_folder(source_root) / filename
    else:
        entered = ui.text("Caminho do arquivo .toml (vazio cancela):")
        if not entered:
            raise Cancelled("Upload cancelado.")
        source = Path(entered).expanduser().absolute()
    agent = read_agent(source)
    if conflicts(agent, local.agents + remote.agents):
        raise AgentsCloudError(f"Esse nome está indisponível: {agent.name} ({agent.file}). Upload cancelado.")
    category = valid_category(ui.text("Categoria do agente:"))
    entered_maintainer = ui.text("Responsável pelo agente (vazio = não informado):")
    maintainer = valid_maintainer(entered_maintainer) if entered_maintainer else None
    categories = {**local.categories, agent.file: category}
    maintainers = dict(local.maintainers)
    if maintainer is not None:
        maintainers[agent.file] = maintainer
    contribution = Bundle([*local.agents, agent], categories, maintainers)
    new_catalog = serialize_catalog(categories, maintainers)
    new_readme = updated_readme(read_readme(root), contribution)
    destination = root / "Agents" / agent.file
    skillshare_record = markdown_record(agent) if catalog_enabled(root) else None
    extras_config = pending_extras_config(root, contribution.agents) if skillshare_record is not None else None
    if skillshare_record is not None and (root / skillshare_record[0]).exists():
        raise AgentsCloudError(f"O arquivo de catálogo {skillshare_record[0]} já existe.")
    ui.emit(f"Origem: {source}\nDestino: {destination}\nNome: {agent.name}\nCategoria: {category}")
    ui.emit(f"Responsável: {maintainer or 'Não informado'}")
    ui.emit("Conteúdo a publicar:\n" + agent.content.decode("utf-8"))
    files = "o agente, catalog.toml e o índice README.md"
    if skillshare_record is not None:
        files += f" e o Markdown gerado {skillshare_record[0].as_posix()}"
    if extras_config is not None:
        files += f" e o Extra individual em {extras_config[0].as_posix()}"
    ui.emit(f"Publicação: {target.display}. O commit incluirá {files}.")
    if not ui.confirm("Deseja copiar, criar o commit e executar git push desta contribuição?"):
        ui.emit("Upload recusado. Nenhum arquivo foi copiado ou publicado.")
        return
    repo.require_clean()
    if repo.head() != initial_head:
        raise AgentsCloudError("HEAD mudou durante a confirmação. Execute upload novamente.")
    # Reconsulta o upstream para detectar publicações ocorridas durante a interação.
    fresh = repo.fetch_upstream()
    if prepared:
        prepared.check_upstream(repo, fresh)
    if (fresh.remote, fresh.branch_ref) != (upstream.remote, upstream.branch_ref):
        raise AgentsCloudError("Upstream mudou durante a confirmação. Execute upload novamente.")
    if repo.push_target(fresh) != target:
        raise AgentsCloudError("Destino de push mudou durante a confirmação. Execute upload novamente.")
    latest = repo.remote_bundle(fresh)
    if conflicts(agent, latest.agents):
        raise AgentsCloudError(f"Esse nome está indisponível: {agent.name} ({agent.file}).")
    if repo.fetch_target(target) != target_tip:
        raise AgentsCloudError("O destino de push avançou durante a confirmação. Execute upload novamente.")
    if fresh.commit != initial_head:
        raise AgentsCloudError("O remoto avançou durante a confirmação. Execute update antes do upload.")
    # Revalida metadados e conteúdo; o usuário aprovou precisamente os bytes exibidos.
    current = load_bundle(root)
    if conflicts(agent, current.agents):
        raise AgentsCloudError(f"Esse nome está indisponível: {agent.name} ({agent.file}).")
    if read_agent(source).content != agent.content:
        raise AgentsCloudError("O agente de origem mudou durante a confirmação. Execute upload novamente.")
    destination.parent.mkdir(exist_ok=True)
    with destination.open("xb") as handle:
        handle.write(agent.content)
    try:
        write_atomic(root / "catalog.toml", new_catalog)
        write_atomic(root / "README.md", new_readme)
        approved = {f"Agents/{agent.file}": agent.content, "catalog.toml": new_catalog, "README.md": new_readme}
        if skillshare_record is not None:
            path, content = skillshare_record
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            with (root / path).open("xb") as handle:
                handle.write(content)
            approved[path.as_posix()] = content
        if extras_config is not None:
            path, content = extras_config
            write_atomic(root / path, content)
            approved[path.as_posix()] = content
        commit = repo.commit_agent(list(approved), agent.name)
        repo.verify_contribution(commit, initial_head, approved)
    except (AgentsCloudError, OSError) as exc:
        raise AgentsCloudError(
            f"Contribuição copiada, mas commit não concluído ou não confirmado: {exc}\n"
            "Arquivos locais foram preservados. Confira git status, valide catálogo/índice e conclua ou desfaça manualmente. Nenhum push foi executado."
        ) from exc
    publish_exact(repo, ui, upstream, target, commit, initial_head, repo.branch())
    ui.emit(f"Agente {agent.name} publicado. Commit: {commit}")


def main(argv: list[str] | None = None, *, default_repo: Path | None = None,
         ui: TerminalUI | None = None, prepared: PreparedCheckout | None = None) -> int:
    args = build_parser(default_repo).parse_args(argv)
    terminal = ui or TerminalUI()
    root = args.repo.expanduser().resolve()
    try:
        if args.command == "update":
            update(root, terminal, prepared)
        elif args.command == "upload":
            upload(root, terminal, prepared)
        else:
            bundle = load_bundle(root)
            if args.command == "validate" or args.check:
                assert_index(root, bundle)
                update_catalog(root, bundle.agents, check=True)
                terminal.emit(f"Validação concluída: {len(bundle.agents)} agente(s), catálogo e índices consistentes.")
            else:
                path = root / "README.md"
                update_catalog(root, bundle.agents)
                write_atomic(path, updated_readme(read_readme(root), bundle))
                terminal.emit("Índice de agentes atualizado no README.md.")
                if catalog_enabled(root):
                    terminal.emit("Catálogo Markdown do Skillshare atualizado.")
        return 0
    except (KeyboardInterrupt, EOFError, Cancelled):
        terminal.emit("Operação cancelada. Etapas já concluídas, se houver, foram preservadas.")
        return 130
    except (AgentsCloudError, OSError, UnicodeError) as exc:
        terminal.emit(sanitize(f"Erro: {exc}"))
        return 1


if __name__ == "__main__":
    sys.exit(main())
