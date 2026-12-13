# Constituição do Projeto — CodeSteer Reforge

Esta Constituição define os princípios permanentes e inegociáveis do **CodeSteer Reforge**. Regras registradas aqui prevalecem sobre qualquer plano de feature, skill ou decisão local de implementação dentro deste repositório.

---

## 1. Missão e Fronteira de Responsabilidade

1. **Propósito único:** transformar sistemas legados em especificações reimaginadas (domínio, arquitetura, UX consolidada e testes de paridade de resultado) empacotadas em *Thin Slices* prontas para execução incremental.
2. **Fronteira explícita:**
   - **Entrada estrutural (opcional/recomendada):** **CodeSteer Atlas** (MCP) e **CodeSteer File Reader MCP**.
   - **Processamento:** **CodeSteer Reforge** (este repositório).
   - **Execução de código alvo (agnóstica de harness):** qualquer harness agêntico de desenvolvimento, IDE com agentes, fluxo *spec-driven* ou equipe de engenharia humana que consuma o pacote de *Thin Slice* exportado.
3. **Separação clara entre especificação e implementação:** o Reforge não impõe nem duplica um loop proprietário de codificação de produção, code review ou PR; ele entrega dossiês autossuficientes e verificáveis para qualquer harness de implementação escolhido pelo usuário.

---

## 2. Princípios Arquiteturais Invioláveis

### P1 — Determinismo antes de LLM
- Toda verificação estrutural, validação de schema, cálculo de métricas KLM-GOMS e checagem de rastreabilidade fechada (`ledger_check.py`) deve ser executada por código Python determinístico e coberta por testes automatizados.
- Nenhum gate de qualidade pode depender apenas de autoavaliação textual do agente LLM.

### P2 — Três Fontes de Verdade Locais (Sem Dependência de Produção)
- O pipeline de descoberta do Reforge opera exclusivamente sobre:
  1. Código-fonte e schemas/DDL estáticos presentes no repositório;
  2. Screenshots do sistema legado fornecidos pelo usuário (opcionais);
  3. Entrevista estruturada com o usuário e inventário de *Shadow IT* (planilhas, fluxos manuais).
- É expressamente fora de escopo exigir acesso a bancos de produção para profiling vivo ou coleta de telemetria/APM em runtime.

### P3 — Imutabilidade do Código Legado Analisado
- Durante toda a execução do Reforge sobre um projeto alvo, a leitura do código legado é estritamente *read-only*.
- Escritas acontecem apenas em `.reforge/` (e na pasta de exportação explicitamente autorizada quando o usuário executa `codesteer-reforge export`).

### P4 — Reengenharia de UX sem Tradução 1:1 Cega
- O framework deve impedir a conversão mecânica tela-a-tela como fluxo padrão.
- Toda consolidação de UI deve ser derivada de momentos de decisão e *Read Models* (*Event Storming* + OOUX/ORCA), atender critérios de *Postura Soberana* (alta densidade informacional e operação *keyboard-first*), demonstrar redução ou justificativa de atrito no orçamento **KLM-GOMS**, e gerar um protótipo clicável validável no Gate 2 antes de qualquer codificação no projeto alvo.

### P5 — Oráculo de Paridade por Resultado e Invariantes (*Outcome Parity*)
- Quando a UX muda (ex.: 10 telas viram 1–2 workspaces), a equivalência é provada na camada de domínio, invariantes de estado e resultados de negócio — nunca por comparação visual 1:1.
- Toda mudança proposital de regra ou fluxo deve constar no `intended-divergence-log.md` aprovado pelo humano.
- A rastreabilidade `Regra Extraída → Decisão (5 vereditos) → Superfície UX (quando aplicável) → Cenário de Paridade` deve fechar em 100% antes do handoff.

### P6 — Julgamento Adversarial Independente
- A verificação da Fase 3 exige subagentes juízes *read-only* isolados (`chesterton-sentinel` e `ux-ergonomics-judge`), calibrados com casos de defeitos plantados em `evals/`.
- O `chesterton-sentinel` tem poder de veto (`BLOCK`) sobre perdas silenciosas de regras ou estados ilegais introduzidos pela fusão de telas.

### P7 — Retrocompatibilidade Plugável via `SourceAdapter`
- O núcleo e os schemas JSON/YAML são 100% agnósticos de linguagem.
- Suporte específico a stacks antigas (como **VB6** e **Delphi**) entra exclusivamente como implementação de `SourceAdapter` em `adapters/`, sem condicionais específicos no núcleo.

### P8 — Portabilidade Multiplataforma Obrigatória (Linux e Windows)
- Todos os scripts determinísticos (`scripts/`), a CLI (`codesteer_reforge/`), os `SourceAdapter`s (`adapters/`) e a suíte de testes (`tests/`) devem ser **100% compatíveis com Linux e Windows** (além de macOS).
- É proibido depender de ferramentas ou sintaxe exclusivas de shell POSIX (`bash`, `zsh`, `ln -s`, `chmod`, `sed`, `awk`, `open`/`xdg-open`) dentro dos scripts executáveis; toda manipulação de arquivos, caminhos e processos deve usar Python puro (`pathlib.Path`, `shutil`, `encoding="utf-8"` explícito e `newline="\n"` em artefatos gerados).
- Toda saída de terminal (`stdout`/`stderr`) dos scripts e da CLI deve suportar UTF-8 de forma segura mesmo em consoles/pipes Windows com codepage legado (como `cp1252`/`cp850`).
- Operações com diferenças entre sistemas de arquivos (como *symlinks* no Windows sem privilégios de Administrador ou Modo Desenvolvedor, separadores `\` vs. `/`, prefixo estendido `\\?\`, caminhos entre unidades/drives distintos e nomes reservados do Windows) devem possuir tratamento determinístico com fallback seguro e cobertura de testes automatizados.

---

## 3. Padrões de Código, Documentação e Qualidade

- **Código:** Python 3.11+, tipado com `type hints`, código e identificadores em **Inglês**, comentários e docstrings explicando o "porquê" em **Português**.
- **Documentação e Schemas:** textos em **Português**; propriedades de JSON Schema em **Inglês** com `description` em **Português**.
- **Compatibilidade de SO:** scripts, CLI, instalador multi-IDE e exemplos testados e compatíveis com **Linux**, **Windows** e **macOS** (com validação automatizada em CI).
- **Critério de pronto por entrega:** todo módulo determinístico novo exige testes unitários (`pytest`) cobrindo caminho feliz e casos de falha/bloqueio; toda alteração em juízes exige validação em `evals/`.
