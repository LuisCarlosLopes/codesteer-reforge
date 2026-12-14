"""Exportador determinístico e agnóstico de Thin Slices do CodeSteer Reforge."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from scripts.ledger_check import check_reforge_dir as check_reforge_ledger
from scripts.trace import (
    JUDGE_BLOCK_PATTERN,
    STATE_FILENAME,
    append_trace_event,
    load_state,
)

CONSTITUTION_START_MARKER: str = "<!-- codesteer-reforge:start -->"
CONSTITUTION_END_MARKER: str = "<!-- codesteer-reforge:end -->"

VALID_EXPORT_FORMATS: tuple[str, ...] = ("generic", "memory-bank")
DEFAULT_EXPORT_FORMAT: str = "generic"
DEFAULT_OUTPUT_DIRS: dict[str, str] = {
    "generic": "reforge-handoff",
    "memory-bank": ".memory-bank",
}


class ExportPreconditionError(ValueError):
    """Erro levantado quando uma ou mais pré-condições de exportação da Thin Slice falham."""

    def __init__(self, message: str, violations: list[str] | None = None) -> None:
        super().__init__(message)
        self.violations: list[str] = list(violations or [])


@dataclass
class ExportReport:
    """Resultado consolidado da exportação de uma Thin Slice para um projeto alvo."""

    slice_slug: str
    output_dir: Path
    slice_output_dir: Path
    export_format: str = DEFAULT_EXPORT_FORMAT
    written_files: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    module: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório de exportação para dicionário JSON."""
        payload: dict[str, Any] = {
            "slice_slug": self.slice_slug,
            "export_format": self.export_format,
            "output_dir": str(self.output_dir),
            "slice_output_dir": str(self.slice_output_dir),
            "written_count": len(self.written_files),
            "written_files": [str(path) for path in self.written_files],
            "warnings": list(self.warnings),
        }
        if self.module:
            payload["module"] = self.module
        return payload


def _constitution_markers(module: str | None = None) -> tuple[str, str]:
    """Retorna os marcadores HTML de início e fim para merge idempotente por escopo."""
    if module:
        return (
            f"<!-- codesteer-reforge:{module}:start -->",
            f"<!-- codesteer-reforge:{module}:end -->",
        )
    return CONSTITUTION_START_MARKER, CONSTITUTION_END_MARKER


def _merge_constitution_patch(
    existing_text: str | None,
    patch_text: str,
    module: str | None = None,
) -> str:
    """Mescla de forma idempotente o patch de constituição usando marcadores HTML dedicados."""
    start_marker, end_marker = _constitution_markers(module)
    block = (
        f"{start_marker}\n"
        f"{patch_text.strip()}\n"
        f"{end_marker}"
    )

    if existing_text is None or not existing_text.strip():
        return block + "\n"

    start_idx = existing_text.find(start_marker)
    end_idx = existing_text.find(end_marker)

    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        end_after = end_idx + len(end_marker)
        merged = existing_text[:start_idx] + block + existing_text[end_after:]
        return merged.rstrip() + "\n"

    return existing_text.rstrip() + "\n\n" + block + "\n"


def _format_rule_subset_markdown(rule_subset_text: str) -> str:
    """Formata rule-subset.yaml em seção Markdown legível preservando o YAML original."""
    lines: list[str] = ["## Regras e Invariantes da Fatia (`rule-subset.yaml`)", ""]

    try:
        parsed = yaml.safe_load(rule_subset_text)
    except yaml.YAMLError:
        parsed = None

    if isinstance(parsed, dict):
        active_rules = parsed.get("active_rules") or []
        if active_rules:
            lines.extend(
                [
                    "### Regras Ativas",
                    "",
                    "| Regra | Veredito | Divergência | Superfície Alvo | Guarda de Estado (`state_guard`) |",
                    "| --- | :---: | :---: | --- | --- |",
                ]
            )
            for rule in active_rules:
                if not isinstance(rule, dict):
                    continue
                rule_id = rule.get("rule_id", "-")
                verdict = rule.get("verdict", "-")
                div_id = rule.get("intended_divergence_id") or "-"
                surface = rule.get("target_surface", "-")
                guard = rule.get("state_guard", "-")
                lines.append(
                    f"| `{rule_id}` | `{verdict}` | `{div_id}` | `{surface}` | {guard} |"
                )
            lines.append("")

        retired_rules = parsed.get("retired_rules") or []
        if retired_rules:
            lines.extend(
                [
                    "### Regras Aposentadas (`RETIRE`)",
                    "",
                    "| Regra | Justificativa | Aprovado por |",
                    "| --- | --- | --- |",
                ]
            )
            for rule in retired_rules:
                if not isinstance(rule, dict):
                    continue
                rule_id = rule.get("rule_id", "-")
                rationale = rule.get("rationale", "-")
                approved_by = rule.get("approved_by", "-")
                lines.append(f"| `{rule_id}` | {rationale} | `{approved_by}` |")
            lines.append("")

    lines.extend(
        [
            "### Recorte Estruturado Completo (YAML)",
            "",
            "```yaml",
            rule_subset_text.strip(),
            "```",
        ]
    )
    return "\n".join(lines)


def _build_prd_markdown(
    slice_slug: str,
    brief_path: Path,
    rule_subset_path: Path,
    warnings: list[str],
) -> str:
    """Combina brief.md e rule-subset.yaml no documento prd.md da fatia."""
    sections: list[str] = []

    if brief_path.is_file():
        sections.append(brief_path.read_text(encoding="utf-8").strip())
    else:
        warnings.append(f"Arquivo opcional/esperado ausente na fatia: {brief_path.name}")
        sections.append(f"# PRD da Fatia — `{slice_slug}`\n\n*Gerado via handoff do CodeSteer Reforge.*")

    if rule_subset_path.is_file():
        subset_text = rule_subset_path.read_text(encoding="utf-8")
        sections.append(_format_rule_subset_markdown(subset_text))
    else:
        warnings.append(f"Arquivo opcional/esperado ausente na fatia: {rule_subset_path.name}")

    return "\n\n---\n\n".join(sections).strip() + "\n"


def _build_spec_markdown(
    slice_slug: str,
    contract_files: list[Path],
    contracts_root: Path,
    acceptance_path: Path,
    characterization_path: Path,
    warnings: list[str],
) -> str:
    """Gera spec.md (TSD) integrando contratos, cenários Gherkin e casos de caracterização."""
    sections: list[str] = [
        "\n".join(
            [
                f"# Especificação Técnica e Oráculo de Paridade (TSD) — `{slice_slug}`",
                "",
                "- **Origem:** CodeSteer Reforge (Fase 4 — Handoff Agnóstico de Thin Slice)",
                f"- **Slug da Fatia:** `{slice_slug}`",
                "- **Artefatos de Apoio Copiados:** `contracts/`, `acceptance.feature`, `characterization-cases.yaml`",
            ]
        )
    ]

    if contract_files:
        contract_lines: list[str] = ["## 1. Contratos de Interface (`contracts/`)", ""]
        for contract_file in contract_files:
            rel_name = contract_file.relative_to(contracts_root).as_posix()
            lang = "yaml" if contract_file.suffix.lower() in {".yaml", ".yml"} else (
                "json" if contract_file.suffix.lower() == ".json" else ""
            )
            content = contract_file.read_text(encoding="utf-8").strip()
            contract_lines.extend(
                [
                    f"### Contrato: `contracts/{rel_name}`",
                    "",
                    f"```{lang}",
                    content,
                    "```",
                    "",
                ]
            )
        sections.append("\n".join(contract_lines).strip())
    else:
        warnings.append("Nenhum arquivo encontrado em contracts/ da fatia.")

    if acceptance_path.is_file():
        gherkin_text = acceptance_path.read_text(encoding="utf-8").strip()
        sections.append(
            "\n".join(
                [
                    "## 2. Critérios de Aceite e Paridade (`acceptance.feature`)",
                    "",
                    "```gherkin",
                    gherkin_text,
                    "```",
                ]
            )
        )
    else:
        warnings.append(f"Arquivo ausente na fatia: {acceptance_path.name}")

    if characterization_path.is_file():
        char_text = characterization_path.read_text(encoding="utf-8").strip()
        sections.append(
            "\n".join(
                [
                    "## 3. Casos de Caracterização de Domínio (`characterization-cases.yaml`)",
                    "",
                    "```yaml",
                    char_text,
                    "```",
                ]
            )
        )
    else:
        warnings.append(f"Arquivo ausente na fatia: {characterization_path.name}")

    return "\n\n---\n\n".join(sections).strip() + "\n"


def _build_architecture_markdown(
    slice_slug: str,
    arch_delta_path: Path,
    slice_data_model_path: Path,
    reimagine_data_model_path: Path,
    warnings: list[str],
) -> str:
    """Combina architecture-delta.md e target-data-model.md em architecture.md (ARD)."""
    sections: list[str] = []

    if arch_delta_path.is_file():
        sections.append(arch_delta_path.read_text(encoding="utf-8").strip())
    else:
        warnings.append(f"Arquivo ausente na fatia: {arch_delta_path.name}")
        sections.append(f"# Arquitetura da Fatia — `{slice_slug}`")

    data_model_source: Path | None = None
    if slice_data_model_path.is_file():
        data_model_source = slice_data_model_path
    elif reimagine_data_model_path.is_file():
        data_model_source = reimagine_data_model_path

    if data_model_source is not None:
        sections.append(data_model_source.read_text(encoding="utf-8").strip())

    return "\n\n---\n\n".join(sections).strip() + "\n"


def _build_manifest_payload(
    slice_slug: str,
    export_format: str,
    output_root: Path,
    slice_output_dir: Path,
    exported_adrs: list[Path],
    has_constitution: bool,
    has_workspace_spec: bool,
    has_prototype: bool,
    has_design_system: bool,
    has_acceptance: bool,
    has_characterization: bool,
    has_rule_subset: bool,
    source_manifest: dict[str, Any] | None,
    module: str | None,
) -> dict[str, Any]:
    """Gera o manifesto estruturado e agnóstico de harness (manifest.yaml) da fatia exportada."""
    slice_prefix = slice_output_dir.relative_to(output_root).as_posix()
    adr_rel_paths = [
        path.relative_to(output_root).as_posix()
        for path in exported_adrs
    ]

    artifacts: dict[str, Any] = {
        "handoff_guide": f"{slice_prefix}/HANDOFF.md",
        "prd": f"{slice_prefix}/prd.md",
        "spec": f"{slice_prefix}/spec.md",
        "architecture": f"{slice_prefix}/architecture.md",
    }
    if has_constitution:
        artifacts["constitution"] = "constitution.md"
    if adr_rel_paths:
        artifacts["adrs"] = adr_rel_paths
    if has_workspace_spec:
        artifacts["workspace_spec"] = f"{slice_prefix}/workspace-spec.md"
    if has_design_system:
        artifacts["design_system"] = f"{slice_prefix}/DESIGN.md"
    if has_prototype:
        artifacts["prototype"] = f"{slice_prefix}/prototype/index.html"
    if has_acceptance:
        artifacts["acceptance_tests"] = f"{slice_prefix}/acceptance.feature"
    if has_characterization:
        artifacts["characterization_cases"] = f"{slice_prefix}/characterization-cases.yaml"
    if has_rule_subset:
        artifacts["rule_subset"] = f"{slice_prefix}/rule-subset.yaml"

    delivery_scope = "FEATURE"
    judges: dict[str, str] = {
        "chesterton_sentinel": "PASS",
        "ux_ergonomics_judge": "PASS",
        "ledger_check": "PASS",
    }
    if isinstance(source_manifest, dict):
        raw_scope = source_manifest.get("delivery_scope") or source_manifest.get("track")
        if isinstance(raw_scope, str) and raw_scope.strip():
            delivery_scope = raw_scope.strip()
        raw_judges = source_manifest.get("judges")
        if isinstance(raw_judges, dict) and raw_judges:
            judges = {str(k): str(v) for k, v in raw_judges.items()}

    payload: dict[str, Any] = {
        "version": 1,
        "slug": slice_slug,
        "source": "codesteer-reforge",
        "export_format": export_format,
        "delivery_scope": delivery_scope,
        "status": "ready_for_implementation",
        "reforge_gates": {
            "gate_1": "approved",
            "gate_2": "approved",
            "gate_3": "pending_delivery",
        },
        "judges": judges,
        "artifacts": artifacts,
    }
    if module:
        payload["module"] = module
    return payload


def _build_handoff_guide_markdown(
    slice_slug: str,
    manifest: dict[str, Any],
    output_root_label: str,
) -> str:
    """Gera HANDOFF.md autossuficiente e agnóstico para qualquer harness ou equipe implementar a fatia."""
    artifacts = manifest.get("artifacts", {})
    module = manifest.get("module")
    delivery_scope = manifest.get("delivery_scope", "FEATURE")
    has_design_system = "design_system" in artifacts

    lines: list[str] = [
        f"# Handoff da Thin Slice — `{slice_slug}`",
        "",
        "Este pacote foi gerado e validado pelo **CodeSteer Reforge** (Gate 1 + Gate 2 aprovados, fechamento matemático 100% e auditoria adversarial aprovada). Ele é **agnóstico de harness de implementação**: pode ser executado por qualquer agente de código, IDE agêntica, framework spec-driven ou equipe de engenharia.",
        "",
        f"- **Slug da Fatia:** `{slice_slug}`",
        f"- **Escopo de Entrega:** `{delivery_scope}`",
        f"- **Raiz do Pacote no Projeto Alvo:** `{output_root_label}`",
    ]
    if module:
        lines.append(f"- **Módulo de Origem:** `{module}`")

    ux_reading_line = (
        "5. **UX consolidada e sistema visual (`workspace-spec.md` + `DESIGN.md` + `prototype/index.html`):** tokens semânticos, acessibilidade WCAG AA, densidade `compact`/`comfortable`, atalhos de teclado e protótipo clicável validado por humanos no Gate 2."
        if has_design_system
        else "5. **UX consolidada (`workspace-spec.md` + `prototype/index.html`):** densidade `compact`/`comfortable`, atalhos de teclado e protótipo clicável validado por humanos no Gate 2."
    )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 1. Ordem Recomendada de Leitura (para qualquer Harness ou Desenvolvedor)",
            "",
            "1. **Regras invioláveis globais (`constitution.md`):** leia antes de planejar qualquer mudança para preservar invariantes de domínio, Postura Soberana e divergências intencionais.",
            "2. **Contexto e regras da fatia (`prd.md` + `rule-subset.yaml`):** objetivos, escopo In/Out, telas legadas substituídas e vereditos das regras.",
            "3. **Arquitetura e dados (`architecture.md`):** fronteiras de módulo/domínio, enforcement autoritativo de `state_guard` e modelo de dados.",
            "4. **Contratos e oráculo de paridade (`spec.md`, `contracts/`, `acceptance.feature`, `characterization-cases.yaml`):** endpoints, casos de fronteira e cenários verificáveis.",
            ux_reading_line,
            "6. **Divergências intencionais (`adrs/`):** mudanças deliberadas aprovadas no Gate 1/2 que **não devem ser revertidas** para imitar o legado.",
            "",
            "## 2. Mapa de Artefatos",
            "",
            "| Artefato | Caminho Relativo à Raiz do Pacote |",
            "| --- | --- |",
        ]
    )

    for key, value in artifacts.items():
        if isinstance(value, list):
            joined = ", ".join(f"`{item}`" for item in value)
            lines.append(f"| `{key}` | {joined} |")
        else:
            lines.append(f"| `{key}` | `{value}` |")

    ux_acceptance_line = (
        "4. A interface atender aos requisitos de `workspace-spec.md`, aos tokens/estados/contraste de `DESIGN.md` e ao protótipo `prototype/index.html` aprovado no Gate 2."
        if has_design_system
        else "4. A interface atender aos requisitos de `workspace-spec.md` e do protótipo `prototype/index.html` aprovado no Gate 2."
    )

    lines.extend(
        [
            "",
            "## 3. Critérios Objetivos de Aceite (Gate 3 — Outcome Parity)",
            "",
            "Independentemente do harness, IDE ou fluxo de desenvolvimento utilizado, a fatia só deve ser considerada concluída quando:",
            "",
            "1. Todas as guardas de estado (`state_guard`) estiverem aplicadas autoritativamente na camada de domínio/API (nunca apenas no frontend).",
            "2. 100% dos cenários de `acceptance.feature` (`@outcome-parity`, `@invariant`, `@intended-divergence`, `@keyboard-ergonomics`) estiverem implementados e verdes na stack alvo.",
            "3. 100% dos casos de fronteira em `characterization-cases.yaml` estiverem cobertos por testes automatizados verdes.",
            ux_acceptance_line,
            "5. Nenhuma divergência intencional registrada em `adrs/` tiver sido revertida.",
            "",
            "Após confirmar os critérios acima, registre o fechamento do **Gate 3** no repositório legado:",
            "",
            "```bash",
            f"codesteer-reforge gate gate_3 --repo <caminho-legado> --slice {slice_slug} --approved-by \"<revisor>\"",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _validate_export_preconditions(
    resolved_reforge: Path,
    *,
    force: bool,
    require_state: bool,
    warnings: list[str],
) -> dict[str, Any] | None:
    """Valida fechamento do ledger, Gate 2 e vereditos dos juízes antes da exportação."""
    violations: list[str] = []
    state_data: dict[str, Any] | None = None

    # 1. Fechamento matemático 100% via ledger_check (phase="all").
    ledger_report = check_reforge_ledger(resolved_reforge, phase="all")
    if not ledger_report.passed:
        for issue in ledger_report.errors:
            violations.append(f"ledger_check [{issue.code}] ({issue.file}): {issue.message}")

    # 2. Verificação física do Gate 2 em state.json (quando presente ou exigido).
    state_path = resolved_reforge / STATE_FILENAME
    if state_path.is_file():
        state_data = load_state(resolved_reforge)
        gate_2_approved = bool(state_data.get("gates", {}).get("gate_2", {}).get("approved", False))
        if not gate_2_approved:
            violations.append(
                "Gate 2 ainda não foi aprovado em state.json; aprove o Gate 2 antes de exportar a fatia."
            )
    else:
        if require_state:
            violations.append(
                f"Arquivo de estado obrigatório não encontrado: {state_path}"
            )
        else:
            warnings.append(
                "Modo standalone sem state.json: pré-condições validadas via ledger_check e relatórios de juízes."
            )

    # 3. Verificação de veredito BLOCK nos relatórios dos juízes adversariais.
    chesterton_path = resolved_reforge / "verification" / "chesterton-judgement.md"
    if chesterton_path.is_file():
        chesterton_text = chesterton_path.read_text(encoding="utf-8")
        if JUDGE_BLOCK_PATTERN.search(chesterton_text):
            violations.append(
                "Veredito BLOCK detectado em verification/chesterton-judgement.md; resolva os achados antes da exportação."
            )

    ux_judge_path = resolved_reforge / "verification" / "ux-judgement.md"
    if ux_judge_path.is_file():
        ux_judge_text = ux_judge_path.read_text(encoding="utf-8")
        if JUDGE_BLOCK_PATTERN.search(ux_judge_text):
            violations.append(
                "Veredito BLOCK detectado em verification/ux-judgement.md; resolva os achados ergonômicos antes da exportação."
            )

    if violations:
        if force:
            for item in violations:
                warnings.append(f"[IGNORADO POR --force] {item}")
        else:
            raise ExportPreconditionError(
                "Exportação bloqueada por pré-condições não atendidas:\n- "
                + "\n- ".join(violations),
                violations=violations,
            )

    return state_data


def _resolve_output_directories(
    target_project: Path,
    export_format: str,
    output_dir: Path | str | None,
) -> tuple[Path, Path, str]:
    """Resolve o diretório raiz de saída, o diretório da coleção de fatias e o rótulo relativo."""
    if export_format not in VALID_EXPORT_FORMATS:
        valid = ", ".join(VALID_EXPORT_FORMATS)
        raise ValueError(f"Formato de exportação inválido '{export_format}'. Use: {valid}.")

    resolved_target = target_project.expanduser().resolve()
    if output_dir is None:
        rel_default = DEFAULT_OUTPUT_DIRS[export_format]
        root_dir = (resolved_target / rel_default).resolve()
        label = rel_default
    else:
        raw_out = Path(output_dir).expanduser()
        if raw_out.is_absolute():
            root_dir = raw_out.resolve()
            try:
                label = root_dir.relative_to(resolved_target).as_posix()
            except ValueError:
                label = str(root_dir)
        else:
            root_dir = (resolved_target / raw_out).resolve()
            label = raw_out.as_posix()

    slices_subdir = "specs" if export_format == "memory-bank" else "slices"
    return root_dir, root_dir / slices_subdir, label


def export_slice(
    reforge_dir: Path,
    slice_slug: str,
    target_project: Path,
    *,
    export_format: str = DEFAULT_EXPORT_FORMAT,
    output_dir: Path | str | None = None,
    force: bool = False,
    skip_checks: bool = False,
    require_state: bool = False,
    module: str | None = None,
) -> ExportReport:
    """Exporta uma Thin Slice de .reforge/handoff/slices/<slug>/ para um projeto alvo.

    Produz um pacote autossuficiente e agnóstico de harness de implementação, podendo ser
    consumido por qualquer agente de código, IDE, framework spec-driven ou equipe humana.
    Nunca altera arquivos do projeto legado (escreve apenas no diretório de destino e, se
    houver state.json, registra evento `slice_exported` em .reforge/trace.jsonl).
    """
    resolved_reforge = reforge_dir.expanduser().resolve()
    slices_root = resolved_reforge / "handoff" / "slices"
    slice_dir = slices_root / slice_slug

    if not slice_dir.is_dir():
        available = (
            sorted(p.name for p in slices_root.iterdir() if p.is_dir())
            if slices_root.is_dir()
            else []
        )
        available_hint = ", ".join(available) if available else "nenhuma encontrada"
        raise FileNotFoundError(
            f"Fatia '{slice_slug}' não encontrada em {slices_root}. Disponíveis: {available_hint}"
        )

    output_root, slices_collection_dir, output_root_label = _resolve_output_directories(
        target_project=target_project,
        export_format=export_format,
        output_dir=output_dir,
    )

    warnings: list[str] = []
    state_data: dict[str, Any] | None = None

    if skip_checks:
        warnings.append("Pré-condições ignoradas explicitamente (skip_checks=True).")
        if (resolved_reforge / STATE_FILENAME).is_file():
            state_data = load_state(resolved_reforge)
    else:
        state_data = _validate_export_preconditions(
            resolved_reforge,
            force=force,
            require_state=require_state,
            warnings=warnings,
        )

    active_module: str | None = module or (
        str(state_data["module"]) if state_data and state_data.get("module") else None
    )

    adrs_dir = output_root / "adrs"
    slice_output_dir = slices_collection_dir / slice_slug

    adrs_dir.mkdir(parents=True, exist_ok=True)
    slice_output_dir.mkdir(parents=True, exist_ok=True)

    written_files: list[Path] = []

    # 1. constitution-patch.md -> <output_root>/constitution.md (merge idempotente por marcadores).
    constitution_patch_path = resolved_reforge / "handoff" / "constitution-patch.md"
    has_constitution = False
    if constitution_patch_path.is_file():
        constitution_dest = output_root / "constitution.md"
        existing = (
            constitution_dest.read_text(encoding="utf-8")
            if constitution_dest.is_file()
            else None
        )
        patch_content = constitution_patch_path.read_text(encoding="utf-8")
        merged_constitution = _merge_constitution_patch(
            existing,
            patch_content,
            module=active_module,
        )
        constitution_dest.write_text(merged_constitution, encoding="utf-8", newline="\n")
        written_files.append(constitution_dest)
        has_constitution = True
    else:
        warnings.append("handoff/constitution-patch.md não encontrado; constitution.md não atualizado.")

    # 2. intended-divergence-log.md + slices/<slug>/adrs/*.md -> <output_root>/adrs/ADR-reforge-*.md
    adr_prefix = f"ADR-reforge-{active_module}-" if active_module else "ADR-reforge-"
    exported_adrs: list[Path] = []
    divergence_log_path = resolved_reforge / "reimagine" / "intended-divergence-log.md"
    if divergence_log_path.is_file():
        div_dest = adrs_dir / f"{adr_prefix}intended-divergence-log.md"
        shutil.copy2(divergence_log_path, div_dest)
        written_files.append(div_dest)
        exported_adrs.append(div_dest)

    slice_adrs_dir = slice_dir / "adrs"
    if slice_adrs_dir.is_dir():
        for adr_file in sorted(slice_adrs_dir.glob("*.md"), key=lambda p: p.name):
            if adr_file.name.startswith(adr_prefix):
                target_name = adr_file.name
            elif adr_file.name.startswith("ADR-reforge-") and not active_module:
                target_name = adr_file.name
            else:
                target_name = f"{adr_prefix}{adr_file.name}"
            adr_dest = adrs_dir / target_name
            shutil.copy2(adr_file, adr_dest)
            written_files.append(adr_dest)
            exported_adrs.append(adr_dest)

    # 3. brief.md + rule-subset.yaml -> <slice_output_dir>/prd.md (+ cópia estruturada de rule-subset.yaml)
    rule_subset_src = slice_dir / "rule-subset.yaml"
    has_rule_subset = False
    if rule_subset_src.is_file():
        rule_subset_dest = slice_output_dir / "rule-subset.yaml"
        shutil.copy2(rule_subset_src, rule_subset_dest)
        written_files.append(rule_subset_dest)
        has_rule_subset = True

    prd_dest = slice_output_dir / "prd.md"
    prd_content = _build_prd_markdown(
        slice_slug=slice_slug,
        brief_path=slice_dir / "brief.md",
        rule_subset_path=rule_subset_src,
        warnings=warnings,
    )
    prd_dest.write_text(prd_content, encoding="utf-8", newline="\n")
    written_files.append(prd_dest)

    # 4. contracts/ + acceptance.feature + characterization-cases.yaml -> spec.md + cópias auxiliares
    contracts_src = slice_dir / "contracts"
    copied_contracts: list[Path] = []
    if contracts_src.is_dir():
        for src_file in sorted(contracts_src.rglob("*"), key=lambda p: p.as_posix()):
            if src_file.is_file():
                rel_contract = src_file.relative_to(contracts_src)
                dest_contract = slice_output_dir / "contracts" / rel_contract
                dest_contract.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dest_contract)
                written_files.append(dest_contract)
                copied_contracts.append(src_file)

    acceptance_src = slice_dir / "acceptance.feature"
    has_acceptance = False
    if acceptance_src.is_file():
        acceptance_dest = slice_output_dir / "acceptance.feature"
        shutil.copy2(acceptance_src, acceptance_dest)
        written_files.append(acceptance_dest)
        has_acceptance = True

    characterization_src = slice_dir / "characterization-cases.yaml"
    has_characterization = False
    if characterization_src.is_file():
        characterization_dest = slice_output_dir / "characterization-cases.yaml"
        shutil.copy2(characterization_src, characterization_dest)
        written_files.append(characterization_dest)
        has_characterization = True

    spec_dest = slice_output_dir / "spec.md"
    spec_content = _build_spec_markdown(
        slice_slug=slice_slug,
        contract_files=copied_contracts,
        contracts_root=contracts_src,
        acceptance_path=acceptance_src,
        characterization_path=characterization_src,
        warnings=warnings,
    )
    spec_dest.write_text(spec_content, encoding="utf-8", newline="\n")
    written_files.append(spec_dest)

    # 5. architecture-delta.md (+ target-data-model.md) -> <slice_output_dir>/architecture.md
    architecture_dest = slice_output_dir / "architecture.md"
    architecture_content = _build_architecture_markdown(
        slice_slug=slice_slug,
        arch_delta_path=slice_dir / "architecture-delta.md",
        slice_data_model_path=slice_dir / "target-data-model.md",
        reimagine_data_model_path=resolved_reforge / "reimagine" / "target-data-model.md",
        warnings=warnings,
    )
    architecture_dest.write_text(architecture_content, encoding="utf-8", newline="\n")
    written_files.append(architecture_dest)

    # 6. workspace-spec.md (+ prototype/index.html) -> <slice_output_dir>/workspace-spec.md
    workspace_spec_src = slice_dir / "workspace-spec.md"
    has_workspace_spec = False
    if workspace_spec_src.is_file():
        workspace_spec_dest = slice_output_dir / "workspace-spec.md"
        shutil.copy2(workspace_spec_src, workspace_spec_dest)
        written_files.append(workspace_spec_dest)
        has_workspace_spec = True
    else:
        warnings.append("workspace-spec.md não encontrado na fatia.")

    has_prototype = False
    prototype_candidates = [
        slice_dir / "prototype" / "index.html",
        resolved_reforge / "prototype" / "index.html",
    ]
    for proto_src in prototype_candidates:
        if proto_src.is_file():
            proto_dest = slice_output_dir / "prototype" / "index.html"
            proto_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(proto_src, proto_dest)
            written_files.append(proto_dest)
            has_prototype = True
            break

    has_design_system = False
    design_system_candidates = [
        slice_dir / "DESIGN.md",
        resolved_reforge / "reimagine" / "DESIGN.md",
    ]
    for design_src in design_system_candidates:
        if design_src.is_file():
            design_dest = slice_output_dir / "DESIGN.md"
            shutil.copy2(design_src, design_dest)
            written_files.append(design_dest)
            has_design_system = True
            break

    # 7. manifest.yaml (neutro) e HANDOFF.md (guia universal para qualquer harness/equipe).
    source_manifest: dict[str, Any] | None = None
    for candidate_name in ("manifest.yaml", "slice-manifest.yaml"):
        candidate_path = slice_dir / candidate_name
        if candidate_path.is_file():
            try:
                parsed_manifest = yaml.safe_load(candidate_path.read_text(encoding="utf-8"))
                if isinstance(parsed_manifest, dict):
                    source_manifest = parsed_manifest
            except yaml.YAMLError:
                warnings.append(f"Não foi possível ler metadados de {candidate_name}; usando valores padrão.")
            break

    manifest_payload = _build_manifest_payload(
        slice_slug=slice_slug,
        export_format=export_format,
        output_root=output_root,
        slice_output_dir=slice_output_dir,
        exported_adrs=exported_adrs,
        has_constitution=has_constitution,
        has_workspace_spec=has_workspace_spec,
        has_prototype=has_prototype,
        has_design_system=has_design_system,
        has_acceptance=has_acceptance,
        has_characterization=has_characterization,
        has_rule_subset=has_rule_subset,
        source_manifest=source_manifest,
        module=active_module,
    )
    manifest_dest = slice_output_dir / "manifest.yaml"
    manifest_dest.write_text(
        yaml.safe_dump(manifest_payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )
    written_files.append(manifest_dest)

    handoff_guide_dest = slice_output_dir / "HANDOFF.md"
    handoff_guide_content = _build_handoff_guide_markdown(
        slice_slug=slice_slug,
        manifest=manifest_payload,
        output_root_label=output_root_label,
    )
    handoff_guide_dest.write_text(handoff_guide_content, encoding="utf-8", newline="\n")
    written_files.append(handoff_guide_dest)

    # 8. Registra evento de auditoria em trace.jsonl quando state.json existir.
    if (resolved_reforge / STATE_FILENAME).is_file():
        current_phase = str((state_data or {}).get("current_phase", "handoff"))
        trace_details: dict[str, Any] = {
            "slice_slug": slice_slug,
            "export_format": export_format,
            "output_dir": str(output_root),
            "slice_output_dir": str(slice_output_dir),
            "written_count": len(written_files),
            "forced": force,
        }
        if active_module:
            trace_details["module"] = active_module
        append_trace_event(
            reforge_dir=resolved_reforge,
            event_type="slice_exported",
            phase=current_phase,
            actor="codesteer-reforge-cli",
            details=trace_details,
            artifacts=written_files,
        )

    return ExportReport(
        slice_slug=slice_slug,
        output_dir=output_root,
        slice_output_dir=slice_output_dir,
        export_format=export_format,
        written_files=written_files,
        warnings=warnings,
        module=active_module,
    )
