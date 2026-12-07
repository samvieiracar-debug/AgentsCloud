---
name: validar-agentscloud
description: Valide os agentes TOML, o catálogo e o índice do repositório AgentsCloud antes de revisar ou publicar uma mudança nos agentes.
---

Na raiz do AgentsCloud, execute `uv run agentscloud validate` para conferir os agentes em `Agents/` e o `catalog.toml`. Execute `uv run agentscloud index --check` para verificar se o índice do README corresponde ao catálogo.

Informe o resultado de cada comando e os arquivos envolvidos em caso de falha. Se o índice estiver desatualizado, indique `uv run agentscloud index` como correção e regenere o índice quando a tarefa incluir corrigir os arquivos.
