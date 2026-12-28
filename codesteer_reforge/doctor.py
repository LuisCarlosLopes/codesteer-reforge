"""Diagnóstico determinístico de prontidão (doctor) do CodeSteer Reforge."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from adapters.registry import create_default_registry
from codesteer_reforge import __version__
from codesteer_reforge.installer import (
    CODEX_MANAGED_HEADER_PREFIX,
    GLOBAL_IDE_AGENT_DIRS,
    GLOBAL_IDE_SKILL_DIRS,
    MANAGED_COPY_MANIFEST_FILENAME,
    PROJECT_IDE_AGENT_DIRS,
    PROJECT_IDE_SKILL_DIRS,
    SUPPORTED_IDES,
    VALID_SCOPES,
    discover_canonical_assets,
    is_managed_generated_file,
    normalize_ide_selection,
)
from codesteer_reforge.paths import (
    get_canonical_reforge_dir,
    get_schemas_dir,
    list_reforge_modules,
    resolve_reforge_dir,
)
from scripts.evidence import verify_evidence_bundle
from scripts.impeccable_bridge import detect_impeccable_installation
from scripts.ledger_check import SCHEMA_FILES
from scripts.trace import load_state

MIN_PYTHON_VERSION: tuple[int, int] = (3, 11)


@dataclass(frozen=True)
class DoctorCheck:
    """Resultado individual de uma verificação determinística do comando doctor."""

    check_id: str
    category: str  # "runtime", "assets", "adapters", "ide", "optional_tool", "session"
    required: bool
    status: str  # "ok", "warn", "fail", "not_configured"
    summary: str
    detail: str = ""
    remediation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa a verificação para dicionário JSON."""
        data: dict[str, Any] = {
            "id": self.check_id,
            "category": self.category,
            "required": self.required,
            "status": self.status,
            "summary": self.summary,
        }
        if self.detail:
            data["detail"] = self.detail
        if self.remediation:
            data["remediation"] = self.remediation
        return data


@dataclass
class DoctorReport:
    """Relatório consolidado de prontidão do ambiente, IDEs e ferramentas opcionais."""

    healthy: bool
    scope_mode: str  # "default" ou "explicit"
    version: str
    platform_info: dict[str, str]
    required_checks: list[DoctorCheck] = field(default_factory=list)
    optional_checks: list[DoctorCheck] = field(default_factory=list)
    ide_checks: list[DoctorCheck] = field(default_factory=list)
    session_checks: list[DoctorCheck] = field(default_factory=list)

    @property
    def failing_checks(self) -> list[DoctorCheck]:
        """Retorna todas as verificações obrigatórias com status 'fail'."""
        all_checks = (
            self.required_checks + self.ide_checks + self.session_checks + self.optional_checks
        )
        return [c for c in all_checks if c.required and c.status == "fail"]

    @property
    def remediation_commands(self) -> list[str]:
        """Lista ordenada e sem duplicatas de comandos sugeridos de remediação."""
        commands: list[str] = []
        for check in (
            self.required_checks + self.ide_checks + self.session_checks + self.optional_checks
        ):
            if check.remediation and check.status in {"fail", "warn"}:
                if check.remediation not in commands:
                    commands.append(check.remediation)
        return commands

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo de diagnóstico para dicionário JSON."""
        return {
            "healthy": self.healthy,
            "scope_mode": self.scope_mode,
            "version": self.version,
            "platform": dict(self.platform_info),
            "summary": {
                "required_total": len(self.required_checks),
                "required_failed": sum(1 for c in self.required_checks if c.status == "fail"),
                "ide_checks_total": len(self.ide_checks),
                "optional_tools_total": len(self.optional_checks),
                "session_checks_total": len(self.session_checks),
                "failing_total": len(self.failing_checks),
            },
            "required_checks": [c.to_dict() for c in self.required_checks],
            "ide_checks": [c.to_dict() for c in self.ide_checks],
            "optional_checks": [c.to_dict() for c in self.optional_checks],
            "session_checks": [c.to_dict() for c in self.session_checks],
            "failing_checks": [c.to_dict() for c in self.failing_checks],
            "remediation_commands": self.remediation_commands,
        }


def _check_python_and_runtime() -> list[DoctorCheck]:
    """Verifica versão do Python e ferramentas de runtime do ambiente local."""
    checks: list[DoctorCheck] = []
    py_ver = sys.version_info[:2]
    py_ok = py_ver >= MIN_PYTHON_VERSION
    checks.append(
        DoctorCheck(
            check_id="python_runtime",
            category="runtime",
            required=True,
            status="ok" if py_ok else "fail",
            summary=f"Python {platform.python_version()} ({'compatível' if py_ok else 'incompatível'})",
            detail=f"Executável: {sys.executable}",
            remediation=None if py_ok else "Instale Python 3.11 ou superior.",
        )
    )

    uv_path = shutil.which("uv")
    checks.append(
        DoctorCheck(
            check_id="uv_toolchain",
            category="runtime",
            required=False,
            status="ok" if uv_path else "warn",
            summary="uv disponível no PATH" if uv_path else "uv não encontrado no PATH (opcional fora de dev)",
            detail=uv_path or "Recomendado para gestão de ambiente e atualizações automáticas.",
            remediation=None if uv_path else "Instale uv: https://docs.astral.sh/uv/",
        )
    )
    return checks


def _check_schemas_and_canonical_assets() -> list[DoctorCheck]:
    """Valida a integridade dos schemas JSON Draft 2020-12 e ativos canônicos (.reforge/)."""
    checks: list[DoctorCheck] = []
    try:
        schemas_dir = get_schemas_dir()
        missing = [
            filename
            for filename in SCHEMA_FILES.values()
            if not (schemas_dir / filename).is_file()
        ]
        if missing:
            checks.append(
                DoctorCheck(
                    check_id="json_schemas",
                    category="assets",
                    required=True,
                    status="fail",
                    summary=f"Schemas JSON ausentes ({len(missing)})",
                    detail=f"Ausentes em {schemas_dir}: {', '.join(missing)}",
                    remediation="Reinstale o pacote codesteer-reforge para restaurar os schemas.",
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    check_id="json_schemas",
                    category="assets",
                    required=True,
                    status="ok",
                    summary=f"{len(SCHEMA_FILES)} schemas JSON Draft 2020-12 íntegros",
                    detail=str(schemas_dir),
                )
            )
    except FileNotFoundError as exc:
        checks.append(
            DoctorCheck(
                check_id="json_schemas",
                category="assets",
                required=True,
                status="fail",
                summary="Diretório de schemas JSON não encontrado",
                detail=str(exc),
                remediation="Reinstale o pacote codesteer-reforge.",
            )
        )

    try:
        canonical_dir = get_canonical_reforge_dir()
        skills, agents = discover_canonical_assets(canonical_dir)
        assets_ok = len(skills) > 0 and len(agents) > 0
        checks.append(
            DoctorCheck(
                check_id="canonical_assets",
                category="assets",
                required=True,
                status="ok" if assets_ok else "fail",
                summary=f"{len(skills)} skills e {len(agents)} juízes read-only disponíveis",
                detail=str(canonical_dir),
                remediation=None if assets_ok else "Verifique o diretório canônico .reforge/.",
            )
        )
    except FileNotFoundError as exc:
        checks.append(
            DoctorCheck(
                check_id="canonical_assets",
                category="assets",
                required=True,
                status="fail",
                summary="Diretório canônico .reforge/ não encontrado",
                detail=str(exc),
                remediation="Reinstale o pacote codesteer-reforge.",
            )
        )

    return checks


def _check_adapters() -> DoctorCheck:
    """Verifica o carregamento do registro padrão de Source Adapters."""
    try:
        registry = create_default_registry()
        names = registry.list_adapters()
        return DoctorCheck(
            check_id="source_adapters",
            category="adapters",
            required=True,
            status="ok" if names else "fail",
            summary=f"{len(names)} Source Adapters registrados ({', '.join(names)})",
        )
    except Exception as exc:  # pragma: no cover - proteção defensiva
        return DoctorCheck(
            check_id="source_adapters",
            category="adapters",
            required=True,
            status="fail",
            summary="Falha ao carregar Source Adapters",
            detail=str(exc),
            remediation="Execute 'uv sync' ou reinstale codesteer-reforge.",
        )


def _validate_managed_copy_manifest(base_dir: Path) -> list[str]:
    """Valida o manifesto de cópias gerenciadas gravado no diretório pai (skill_base ou agent_base)."""
    manifest = base_dir / MANAGED_COPY_MANIFEST_FILENAME
    if not manifest.exists() and not manifest.is_symlink():
        return []
    if manifest.is_symlink() and not manifest.exists():
        return [f"symlink quebrado no manifesto: {manifest}"]
    if not manifest.is_file():
        return [f"manifesto inválido em {manifest}"]

    try:
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"manifesto corrompido em {manifest}: {exc}"]

    if not isinstance(manifest_data, dict):
        return [f"manifesto inválido em {manifest}"]
    entries = manifest_data.get("entries")
    if entries is not None and not isinstance(entries, dict):
        return [f"manifesto inválido em {manifest}: campo 'entries' deve ser objeto"]
    return []


def _parse_markdown_frontmatter(raw_text: str) -> dict[str, Any] | None:
    """Faz parse opcional de frontmatter YAML em arquivos Markdown gerados para IDEs."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    match = re.match(r"^---\n(.*?)\n---\n", normalized, re.DOTALL)
    if match is None:
        return None
    parsed = yaml.safe_load(match.group(1))
    return parsed if isinstance(parsed, dict) else {}


def _inspect_single_ide(
    ide: str,
    *,
    scope: str,
    target_root: Path,
    expected_skills: list[str],
    expected_agents: list[str],
    explicit_scope: bool,
) -> DoctorCheck:
    """Inspeciona integridade de instalação (symlinks, cópias gerenciadas e formatos nativos) para uma IDE."""
    skill_base = (
        target_root / (PROJECT_IDE_SKILL_DIRS[ide] if scope == "project" else GLOBAL_IDE_SKILL_DIRS[ide])
    )
    agent_base = (
        target_root / (PROJECT_IDE_AGENT_DIRS[ide] if scope == "project" else GLOBAL_IDE_AGENT_DIRS[ide])
    )

    broken_entries: list[str] = []
    # Valida manifestos de cópia gerenciada (Windows / --copy) nos diretórios pai corretos.
    broken_entries.extend(_validate_managed_copy_manifest(skill_base))
    broken_entries.extend(_validate_managed_copy_manifest(agent_base))

    present_skills = 0
    for skill_name in expected_skills:
        dest = skill_base / skill_name
        if dest.is_symlink():
            if dest.exists():
                present_skills += 1
            else:
                broken_entries.append(f"symlink quebrado: {dest}")
        elif dest.is_dir() and (dest / "SKILL.md").is_file():
            present_skills += 1

    present_agents = 0
    present_judge_skills = 0
    for agent_name in expected_agents:
        if ide == "codex":
            dest = agent_base / f"{agent_name}.toml"
            if dest.is_symlink() and not dest.exists():
                broken_entries.append(f"symlink quebrado: {dest}")
            elif dest.is_file():
                try:
                    raw = dest.read_text(encoding="utf-8")
                    parsed_toml = tomllib.loads(raw)
                    if (
                        CODEX_MANAGED_HEADER_PREFIX in raw
                        and parsed_toml.get("sandbox_mode") != "read-only"
                    ):
                        broken_entries.append(f"sandbox_mode='read-only' ausente em {dest}")
                    else:
                        present_agents += 1
                except (OSError, tomllib.TOMLDecodeError) as exc:
                    broken_entries.append(f"TOML inválido em {dest}: {exc}")
        elif ide == "kiro":
            dest = agent_base / f"{agent_name}.json"
            if dest.is_symlink() and not dest.exists():
                broken_entries.append(f"symlink quebrado: {dest}")
            elif dest.is_file():
                try:
                    parsed_json = json.loads(dest.read_text(encoding="utf-8"))
                    if (
                        not isinstance(parsed_json, dict)
                        or not parsed_json.get("name")
                        or not parsed_json.get("prompt")
                    ):
                        broken_entries.append(f"JSON de agente Kiro incompleto em {dest}")
                    else:
                        present_agents += 1
                except (OSError, ValueError) as exc:
                    broken_entries.append(f"JSON inválido em {dest}: {exc}")
        elif ide == "copilot":
            dest = agent_base / f"{agent_name}.agent.md"
            if dest.is_symlink():
                if dest.exists():
                    present_agents += 1
                else:
                    broken_entries.append(f"symlink quebrado: {dest}")
            elif dest.is_file():
                try:
                    dest.read_text(encoding="utf-8")
                    present_agents += 1
                except (OSError, UnicodeDecodeError) as exc:
                    broken_entries.append(f"arquivo .agent.md ilegível em {dest}: {exc}")
        elif ide == "claude":
            dest = agent_base / f"{agent_name}.md"
            if dest.is_symlink():
                if dest.exists():
                    present_agents += 1
                else:
                    broken_entries.append(f"symlink quebrado: {dest}")
            elif dest.is_file():
                try:
                    raw = dest.read_text(encoding="utf-8")
                    fm = _parse_markdown_frontmatter(raw)
                    if is_managed_generated_file(dest, "markdown") and (
                        fm is None or "disallowedTools" not in fm
                    ):
                        broken_entries.append(
                            f"frontmatter disallowedTools ausente em agente Claude Code {dest}"
                        )
                    else:
                        present_agents += 1
                except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
                    broken_entries.append(f"frontmatter inválido em {dest}: {exc}")
        else:
            dest = agent_base / f"{agent_name}.md"
            if dest.is_symlink():
                if dest.exists():
                    present_agents += 1
                else:
                    broken_entries.append(f"symlink quebrado: {dest}")
            elif dest.is_file():
                present_agents += 1

        # Antigravity também exige os juízes como skills invocáveis em contexto limpo.
        if ide == "antigravity":
            judge_skill_file = skill_base / agent_name / "SKILL.md"
            if judge_skill_file.is_symlink():
                if judge_skill_file.exists():
                    present_judge_skills += 1
                else:
                    broken_entries.append(f"symlink quebrado: {judge_skill_file}")
            elif judge_skill_file.is_file():
                present_judge_skills += 1

    expected_judge_skills = len(expected_agents) if ide == "antigravity" else 0
    total_expected = len(expected_skills) + len(expected_agents) + expected_judge_skills
    total_present = present_skills + present_agents + present_judge_skills
    install_cmd = (
        f"codesteer-reforge install --ide {ide} --scope {scope}"
        + (f" --target {target_root}" if scope == "project" else "")
    )
    judge_skill_suffix = (
        f", {present_judge_skills}/{expected_judge_skills} judge skills"
        if ide == "antigravity"
        else ""
    )

    if broken_entries:
        return DoctorCheck(
            check_id=f"ide_{ide}_{scope}",
            category="ide",
            required=True,
            status="fail",
            summary=f"{ide} ({scope}): instalação corrompida ({len(broken_entries)} erro(s))",
            detail="; ".join(broken_entries),
            remediation=install_cmd,
        )

    if total_present == total_expected and total_expected > 0:
        return DoctorCheck(
            check_id=f"ide_{ide}_{scope}",
            category="ide",
            required=explicit_scope,
            status="ok",
            summary=(
                f"{ide} ({scope}): completo ({present_skills}/{len(expected_skills)} skills, "
                f"{present_agents}/{len(expected_agents)} juízes{judge_skill_suffix})"
            ),
            detail=f"Skills: {skill_base} | Agentes: {agent_base}",
        )

    if total_present > 0:
        return DoctorCheck(
            check_id=f"ide_{ide}_{scope}",
            category="ide",
            required=True,
            status="fail" if explicit_scope else "warn",
            summary=(
                f"{ide} ({scope}): instalação parcial ({present_skills}/{len(expected_skills)} skills, "
                f"{present_agents}/{len(expected_agents)} juízes{judge_skill_suffix})"
            ),
            detail=f"Skills: {skill_base} | Agentes: {agent_base}",
            remediation=install_cmd,
        )

    # Não instalado: falha apenas se o usuário pediu explicitamente este escopo de IDE.
    return DoctorCheck(
        check_id=f"ide_{ide}_{scope}",
        category="ide",
        required=explicit_scope,
        status="fail" if explicit_scope else "not_configured",
        summary=f"{ide} ({scope}): não instalado",
        detail=f"Destino esperado: {skill_base}",
        remediation=install_cmd,
    )


def _check_optional_tools(repo: Path | None = None) -> list[DoctorCheck]:
    """Verifica ferramentas complementares opcionais/sugeridas (nunca bloqueiam healthy)."""
    checks: list[DoctorCheck] = []

    # 1. CodeSteer Atlas — explicitamente SUGERIDO/OPCIONAL, nunca mandatório.
    atlas_cli = shutil.which("atlas-index")
    atlas_index_present = bool(repo is not None and (repo / ".code-index").is_dir())
    if atlas_cli and atlas_index_present:
        checks.append(
            DoctorCheck(
                check_id="optional_codesteer_atlas",
                category="optional_tool",
                required=False,
                status="ok",
                summary="CodeSteer Atlas (sugerido/opcional): ativo (.code-index + atlas-index)",
                detail=f"CLI: {atlas_cli} | Índice: {repo / '.code-index'}",
            )
        )
    elif atlas_cli:
        checks.append(
            DoctorCheck(
                check_id="optional_codesteer_atlas",
                category="optional_tool",
                required=False,
                status="ok",
                summary="CodeSteer Atlas (sugerido/opcional): CLI instalada (índice local opcional)",
                detail=f"CLI: {atlas_cli}. O Reforge funciona sem Atlas; em bases médias/grandes, indexar reduz tokens.",
                remediation=(
                    f"atlas-index --workspace {repo}" if repo is not None else "atlas-index --workspace ."
                ),
            )
        )
    elif atlas_index_present:
        checks.append(
            DoctorCheck(
                check_id="optional_codesteer_atlas",
                category="optional_tool",
                required=False,
                status="ok",
                summary="CodeSteer Atlas (sugerido/opcional): índice .code-index encontrado no repositório",
                detail=f"Índice: {repo / '.code-index'}",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                check_id="optional_codesteer_atlas",
                category="optional_tool",
                required=False,
                status="not_configured",
                summary="CodeSteer Atlas (sugerido/opcional): não configurado — operação normal em modo autônomo",
                detail=(
                    "O CodeSteer Atlas não é mandatório. Para bases médias/grandes, sugerimos instalá-lo "
                    "para consultas AST/SQL/grafo com menor consumo de tokens."
                ),
            )
        )

    # 2. pbakaus/impeccable — explicitamente OPCIONAL/SUGERIDO (ADR-009), nunca bloqueia healthy.
    impeccable_info = detect_impeccable_installation(allow_npx=False)
    if impeccable_info.available:
        checks.append(
            DoctorCheck(
                check_id="optional_impeccable",
                category="optional_tool",
                required=False,
                status="ok",
                summary=f"Impeccable (sugerido/opcional): ativo ({impeccable_info.mode})",
                detail=(
                    f"{impeccable_info.detail}. Use `codesteer-reforge prototype-check --with-impeccable` "
                    "para somar a detecção visual anti-slop sobre .reforge/prototype/index.html."
                ),
            )
        )
    else:
        checks.append(
            DoctorCheck(
                check_id="optional_impeccable",
                category="optional_tool",
                required=False,
                status="not_configured",
                summary="Impeccable (sugerido/opcional): não configurado — operação normal com prototype_check.py nativo",
                detail=(
                    "O pbakaus/impeccable não é obrigatório. Quando instalado, adiciona 63 regras "
                    "determinísticas anti-slop e refinamento visual sobre .reforge/prototype/index.html "
                    "e sobre o código da nova stack após o handoff."
                ),
                remediation="npx impeccable install",
            )
        )

    return checks


def _check_repo_session(repo: Path, module: str | None = None) -> list[DoctorCheck]:
    """Inspeciona o estado da sessão Reforge e integridade do pacote de evidências em um repositório."""
    checks: list[DoctorCheck] = []
    resolved_repo = repo.expanduser().resolve()
    if not resolved_repo.exists() or not resolved_repo.is_dir():
        checks.append(
            DoctorCheck(
                check_id="session_repo_path",
                category="session",
                required=True,
                status="fail",
                summary=f"Repositório alvo não encontrado: {repo}",
                remediation="Informe um diretório válido em --repo.",
            )
        )
        return checks

    reforge_dir = resolve_reforge_dir(resolved_repo, module=module)
    modules = list_reforge_modules(resolved_repo) if module is None else []

    try:
        state = load_state(reforge_dir)
        checks.append(
            DoctorCheck(
                check_id="session_state",
                category="session",
                required=False,
                status="ok",
                summary=(
                    f"Sessão inicializada (fase={state.get('current_phase', '-')}, "
                    f"adaptador={state.get('adapter', '-')})"
                ),
                detail=str(reforge_dir / "state.json"),
            )
        )
    except FileNotFoundError:
        if modules:
            checks.append(
                DoctorCheck(
                    check_id="session_state",
                    category="session",
                    required=False,
                    status="ok",
                    summary=f"Projeto multi-módulo detectado ({len(modules)} módulo(s): {', '.join(s for s, _ in modules)})",
                    detail=str(resolved_repo / ".reforge" / "modules"),
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    check_id="session_state",
                    category="session",
                    required=False,
                    status="not_configured",
                    summary="Sessão Reforge ainda não inicializada neste repositório",
                    detail=str(reforge_dir),
                    remediation=f"codesteer-reforge init --repo {resolved_repo} --write-inventory",
                )
            )

    # Verifica integridade criptográfica do evidence-bundle.yaml se existir.
    ev_report = verify_evidence_bundle(reforge_dir)
    if ev_report["exists"]:
        if ev_report["valid"]:
            checks.append(
                DoctorCheck(
                    check_id="session_evidence_bundle",
                    category="session",
                    required=True,
                    status="ok",
                    summary=f"Evidence bundle autenticado ({ev_report['records_count']} registro(s))",
                    detail=str(ev_report["bundle_path"]),
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    check_id="session_evidence_bundle",
                    category="session",
                    required=True,
                    status="fail",
                    summary=f"Evidence bundle com falha de integridade ({len(ev_report['issues'])} erro(s))",
                    detail="; ".join(str(i.get("message")) for i in ev_report["issues"][:3]),
                    remediation=f"codesteer-reforge evidence verify --repo {resolved_repo}",
                )
            )

    # Verifica se há binários ilegíveis pendentes e orienta triagem ou importação de evidência estática.
    gaps_file = reforge_dir / "discovery" / "unreadable-binaries-gaps.yaml"
    if gaps_file.is_file():
        checks.append(
            DoctorCheck(
                check_id="session_binary_gaps",
                category="session",
                required=False,
                status="warn",
                summary="Artefatos binários sem código-fonte detectados (unreadable-binaries-gaps.yaml)",
                detail=(
                    "Faça triagem humana no Gate 1 ou importe evidência estática externa autenticada "
                    "com 'codesteer-reforge evidence import'."
                ),
                remediation=f"codesteer-reforge inspect {resolved_repo} --view unknowns",
            )
        )

    return checks


def run_doctor(
    *,
    ide: str | None = None,
    scope: str = "project",
    target: Path | None = None,
    repo: Path | None = None,
    module: str | None = None,
    home_dir: Path | None = None,
) -> DoctorReport:
    """Executa diagnóstico determinístico completo do ambiente, IDEs, ferramentas opcionais e sessão."""
    if scope not in VALID_SCOPES:
        raise ValueError(f"Escopo inválido '{scope}'. Use um de: {', '.join(VALID_SCOPES)}.")

    explicit_ide_scope = ide is not None
    selected_ides = (
        normalize_ide_selection(ide) if ide is not None else list(SUPPORTED_IDES)
    )

    required_checks: list[DoctorCheck] = []
    required_checks.extend(_check_python_and_runtime())
    required_checks.extend(_check_schemas_and_canonical_assets())
    required_checks.append(_check_adapters())

    # Descobre lista esperada de skills e juízes para auditar instalações das IDEs.
    try:
        canonical_dir = get_canonical_reforge_dir()
        skills_paths, agent_paths = discover_canonical_assets(canonical_dir)
        expected_skills = [p.name for p in skills_paths]
        expected_agents = [p.stem for p in agent_paths]
    except FileNotFoundError:
        expected_skills = []
        expected_agents = []

    resolved_home = (home_dir or Path.home()).expanduser().resolve()
    resolved_target = (
        resolved_home if scope == "global" else (target or repo or Path.cwd()).expanduser().resolve()
    )

    ide_checks: list[DoctorCheck] = []
    for ide_name in selected_ides:
        ide_checks.append(
            _inspect_single_ide(
                ide_name,
                scope=scope,
                target_root=resolved_target,
                expected_skills=expected_skills,
                expected_agents=expected_agents,
                explicit_scope=explicit_ide_scope,
            )
        )

    resolved_repo = repo.expanduser().resolve() if repo is not None else None
    optional_checks = _check_optional_tools(repo=resolved_repo)
    session_checks = (
        _check_repo_session(resolved_repo, module=module) if resolved_repo is not None else []
    )

    all_required = [
        c
        for c in (required_checks + ide_checks + session_checks + optional_checks)
        if c.required
    ]
    healthy = all(c.status != "fail" for c in all_required)

    return DoctorReport(
        healthy=healthy,
        scope_mode="explicit" if explicit_ide_scope else "default",
        version=__version__,
        platform_info={
            "os": platform.system(),
            "release": platform.release(),
            "python": platform.python_version(),
            "cwd": str(Path.cwd()),
            "encoding": sys.stdout.encoding or os.device_encoding(1) or "utf-8",
        },
        required_checks=required_checks,
        optional_checks=optional_checks,
        ide_checks=ide_checks,
        session_checks=session_checks,
    )
