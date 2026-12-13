"""Instalador multi-IDE via symlinks e geração determinística de subagentes a partir de .reforge/."""

from __future__ import annotations

import json
import os
import re
import shutil
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from codesteer_reforge.paths import get_canonical_reforge_dir

SUPPORTED_IDES: tuple[str, ...] = (
    "cursor",
    "claude",
    "antigravity",
    "copilot",
    "kiro",
    "codex",
)
VALID_SCOPES: tuple[str, ...] = ("project", "global")

# Prefixo identificador gravado no topo de arquivos gerados (ex.: TOML de subagentes do Codex).
CODEX_MANAGED_HEADER_PREFIX: str = "# Managed by codesteer-reforge"

# Mapeamento de diretórios base por IDE no escopo de projeto (relativo a target_root).
PROJECT_IDE_DIRS: dict[str, Path] = {
    "cursor": Path(".cursor"),
    "claude": Path(".claude"),
    "antigravity": Path(".agent"),
    "copilot": Path(".github"),
    "kiro": Path(".kiro"),
    "codex": Path(".codex"),
}

# Mapeamento de diretórios base por IDE no escopo global (relativo a Path.home()).
GLOBAL_IDE_DIRS: dict[str, Path] = {
    "cursor": Path(".cursor"),
    "claude": Path(".claude"),
    "antigravity": Path(".gemini") / "antigravity",
    "copilot": Path(".copilot"),
    "kiro": Path(".kiro"),
    "codex": Path(".codex"),
}

# Diretórios de destino para skills por IDE (Codex segue o padrão aberto .agents/skills/).
PROJECT_IDE_SKILL_DIRS: dict[str, Path] = {
    "cursor": Path(".cursor") / "skills",
    "claude": Path(".claude") / "skills",
    "antigravity": Path(".agent") / "skills",
    "copilot": Path(".github") / "skills",
    "kiro": Path(".kiro") / "skills",
    "codex": Path(".agents") / "skills",
}

GLOBAL_IDE_SKILL_DIRS: dict[str, Path] = {
    "cursor": Path(".cursor") / "skills",
    "claude": Path(".claude") / "skills",
    "antigravity": Path(".gemini") / "antigravity" / "skills",
    "copilot": Path(".copilot") / "skills",
    "kiro": Path(".kiro") / "skills",
    "codex": Path(".agents") / "skills",
}

# Diretórios de destino para subagentes por IDE.
PROJECT_IDE_AGENT_DIRS: dict[str, Path] = {
    ide: base / "agents" for ide, base in PROJECT_IDE_DIRS.items()
}

GLOBAL_IDE_AGENT_DIRS: dict[str, Path] = {
    ide: base / "agents" for ide, base in GLOBAL_IDE_DIRS.items()
}


@dataclass(frozen=True)
class LinkAction:
    """Representa o resultado de uma operação de instalação/remoção de skill ou subagente."""

    ide: str
    kind: str  # "skill" ou "agent"
    name: str
    source: Path
    destination: Path
    status: str  # "created", "updated", "skipped", "removed" ou "conflict"
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serializa a ação de symlink para dicionário JSON."""
        return {
            "ide": self.ide,
            "kind": self.kind,
            "name": self.name,
            "source": str(self.source),
            "destination": str(self.destination),
            "status": self.status,
            "reason": self.reason,
        }


@dataclass
class InstallReport:
    """Relatório estruturado da instalação ou desinstalação multi-IDE via symlinks."""

    scope: str
    target_root: Path
    canonical_dir: Path
    ides: list[str]
    dry_run: bool = False
    uninstall: bool = False
    created: list[LinkAction] = field(default_factory=list)
    updated: list[LinkAction] = field(default_factory=list)
    skipped: list[LinkAction] = field(default_factory=list)
    removed: list[LinkAction] = field(default_factory=list)
    conflicts: list[LinkAction] = field(default_factory=list)

    @property
    def has_conflicts(self) -> bool:
        """Indica se houve conflito com arquivos reais ou symlinks externos do usuário."""
        return len(self.conflicts) > 0

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo de instalação para dicionário JSON."""
        return {
            "scope": self.scope,
            "target_root": str(self.target_root),
            "canonical_dir": str(self.canonical_dir),
            "ides": list(self.ides),
            "dry_run": self.dry_run,
            "uninstall": self.uninstall,
            "has_conflicts": self.has_conflicts,
            "summary": {
                "created": len(self.created),
                "updated": len(self.updated),
                "skipped": len(self.skipped),
                "removed": len(self.removed),
                "conflicts": len(self.conflicts),
            },
            "created": [item.to_dict() for item in self.created],
            "updated": [item.to_dict() for item in self.updated],
            "skipped": [item.to_dict() for item in self.skipped],
            "removed": [item.to_dict() for item in self.removed],
            "conflicts": [item.to_dict() for item in self.conflicts],
        }


def normalize_ide_selection(ide: str | Sequence[str]) -> list[str]:
    """Normaliza e valida a seleção de IDEs ('all', nome único, CSV ou lista)."""
    raw_items: list[str]
    if isinstance(ide, str):
        raw_items = [part.strip().lower() for part in ide.split(",") if part.strip()]
    else:
        raw_items = [str(item).strip().lower() for item in ide if str(item).strip()]

    if not raw_items:
        raise ValueError(
            f"Informe ao menos uma IDE válida ({', '.join(SUPPORTED_IDES)}) ou 'all'."
        )

    if "all" in raw_items:
        return list(SUPPORTED_IDES)

    selected: list[str] = []
    for name in raw_items:
        if name not in SUPPORTED_IDES:
            raise ValueError(
                f"IDE inválida '{name}'. IDEs suportadas: {', '.join(SUPPORTED_IDES)} ou 'all'."
            )
        if name not in selected:
            selected.append(name)
    return selected


def discover_canonical_assets(canonical_dir: Path) -> tuple[list[Path], list[Path]]:
    """Lista ordenadamente as skills (diretórios com SKILL.md) e subagentes (*.md) canônicos."""
    resolved = canonical_dir.resolve()
    skills_dir = resolved / "skills"
    agents_dir = resolved / "agents"

    skills: list[Path] = []
    if skills_dir.is_dir():
        for entry in sorted(skills_dir.iterdir(), key=lambda p: p.name):
            if entry.is_dir() and (entry / "SKILL.md").is_file():
                skills.append(entry.resolve())

    agents: list[Path] = []
    if agents_dir.is_dir():
        for entry in sorted(agents_dir.iterdir(), key=lambda p: p.name):
            if entry.is_file() and entry.suffix.lower() == ".md":
                agents.append(entry.resolve())

    return skills, agents


def _is_path_inside(child: Path, parent: Path) -> bool:
    """Verifica se um caminho resolvido está contido dentro de um diretório pai."""
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _symlink_points_to_canonical(link_path: Path, canonical_dir: Path) -> bool:
    """Verifica com segurança se um symlink existente aponta para dentro de .reforge/."""
    if not link_path.is_symlink():
        return False
    try:
        raw_target = Path(os.readlink(link_path))
        resolved_target = (
            raw_target if raw_target.is_absolute() else (link_path.parent / raw_target)
        ).resolve()
    except OSError:
        return False

    if _is_path_inside(resolved_target, canonical_dir):
        return True

    # Trata symlinks antigos ou de outra cópia canônica (.reforge/, _reforge/ ou bundled_reforge/).
    parts = resolved_target.parts
    for idx, part in enumerate(parts):
        if part in {".reforge", "_reforge", "bundled_reforge"} and idx + 1 < len(parts):
            if parts[idx + 1] in {"skills", "agents"}:
                return True
    return False


def _compute_link_target(
    source: Path,
    destination: Path,
    scope: str,
    target_root: Path,
) -> Path:
    """Escolhe symlink relativo limpo dentro do mesmo projeto ou absoluto quando externo/global."""
    resolved_source = source.resolve()
    if scope == "project" and _is_path_inside(resolved_source, target_root):
        rel_target = os.path.relpath(resolved_source, start=destination.parent)
        return Path(rel_target)
    return resolved_source


def _resolve_ide_asset_dir(
    ide: str,
    kind: str,
    scope: str,
    target_root: Path,
    home_dir: Path,
) -> Path:
    """Retorna o diretório de destino de skills ou agents para uma IDE conforme o escopo."""
    base_root = target_root if scope == "project" else home_dir
    if kind == "skill":
        mapping = PROJECT_IDE_SKILL_DIRS if scope == "project" else GLOBAL_IDE_SKILL_DIRS
    else:
        mapping = PROJECT_IDE_AGENT_DIRS if scope == "project" else GLOBAL_IDE_AGENT_DIRS
    return base_root / mapping[ide]


def _format_toml_multiline_basic_string(value: str) -> str:
    """Serializa texto arbitrário em string TOML básica multilinha válida."""
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    escaped = normalized.replace("\\", "\\\\")
    escaped = escaped.replace('"""', '""\\"')
    escaped = re.sub(
        r"[\x00-\x08\x0b-\x1f\x7f]",
        lambda m: f"\\u{ord(m.group(0)):04x}",
        escaped,
    )
    return f'"""\n{escaped}\n"""'


def render_codex_agent_toml(agent_md_path: Path) -> tuple[str, str]:
    """Converte um subagente Markdown canônico (.reforge/agents/*.md) para TOML do Codex.

    Segue o schema oficial de custom agents do Codex (`name`, `description` e
    `developer_instructions`), validando o resultado com `tomllib.loads()`.
    """
    raw_text = agent_md_path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    frontmatter: dict[str, Any] = {}
    body = raw_text.strip()

    match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw_text, re.DOTALL)
    if match is not None:
        parsed_fm = yaml.safe_load(match.group(1))
        if isinstance(parsed_fm, dict):
            frontmatter = parsed_fm
        body = match.group(2).strip()

    agent_name = str(frontmatter.get("name") or agent_md_path.stem).strip()
    description = str(
        frontmatter.get("description")
        or f"Subagente canônico {agent_name} do CodeSteer Reforge."
    ).strip()

    header = (
        f"{CODEX_MANAGED_HEADER_PREFIX} "
        f"(source: {agent_md_path.name}) — não edite manualmente."
    )
    rendered = (
        f"{header}\n"
        f"name = {json.dumps(agent_name, ensure_ascii=False)}\n"
        f"description = {json.dumps(description, ensure_ascii=False)}\n"
        f"developer_instructions = {_format_toml_multiline_basic_string(body)}\n"
    )

    # Garante determinismo e validade sintática do TOML gerado via stdlib tomllib.
    parsed = tomllib.loads(rendered)
    if parsed.get("name") != agent_name or parsed.get("description") != description:
        raise ValueError(f"Falha ao validar TOML gerado para subagente Codex: {agent_md_path}")

    return f"{agent_md_path.stem}.toml", rendered


def _is_managed_codex_agent_file(path: Path) -> bool:
    """Verifica se um arquivo TOML existente foi gerado e é gerenciado pelo CodeSteer Reforge."""
    if not path.is_file() or path.is_symlink():
        return False
    try:
        first_line = path.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, UnicodeDecodeError, IndexError):
        return False
    return first_line.startswith(CODEX_MANAGED_HEADER_PREFIX)


def _remove_existing_path(path: Path) -> None:
    """Remove arquivo, symlink ou diretório existente quando autorizado por force=True."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def install_reforge_assets(
    ide: str | Sequence[str] = "all",
    scope: str = "project",
    target_root: Path | None = None,
    *,
    dry_run: bool = False,
    uninstall: bool = False,
    force: bool = False,
    canonical_dir: Path | None = None,
    home_dir: Path | None = None,
) -> InstallReport:
    """Cria, atualiza ou remove skills e subagentes de .reforge/ para as IDEs/harnesses suportados.

    A operação é estritamente idempotente e compatível com macOS e Linux:
    - Para skills (em todas as IDEs, incluindo `.agents/skills/` no Codex) e subagentes `.md`,
      cria symlinks idempotentes apontando para `.reforge/`.
    - Para subagentes do Codex, gera arquivos `.toml` gerenciados em `.codex/agents/` (ou
      `~/.codex/agents/`), seguindo o schema oficial de custom agents do Codex.
    - Na instalação, nunca sobrescreve arquivos reais do usuário sem `force=True`.
    - Na desinstalação (`uninstall=True`), remove exclusivamente symlinks e arquivos TOML
      gerenciados pelo CodeSteer Reforge, preservando arquivos reais do usuário.
    """
    normalized_scope = scope.strip().lower()
    if normalized_scope not in VALID_SCOPES:
        raise ValueError(
            f"Escopo inválido '{scope}'. Use um de: {', '.join(VALID_SCOPES)}."
        )

    selected_ides = normalize_ide_selection(ide)
    resolved_canonical = (
        canonical_dir.expanduser().resolve()
        if canonical_dir is not None
        else get_canonical_reforge_dir()
    )
    if not resolved_canonical.is_dir():
        raise FileNotFoundError(
            f"Diretório canônico .reforge não encontrado: {resolved_canonical}"
        )

    resolved_home = (home_dir or Path.home()).expanduser().resolve()
    resolved_root = (
        (target_root or Path.cwd()).expanduser().resolve()
        if normalized_scope == "project"
        else resolved_home
    )

    skills, agents = discover_canonical_assets(resolved_canonical)
    assets: list[tuple[str, str, Path]] = [
        ("skill", skill_dir.name, skill_dir) for skill_dir in skills
    ] + [("agent", agent_file.name, agent_file) for agent_file in agents]

    report = InstallReport(
        scope=normalized_scope,
        target_root=resolved_root,
        canonical_dir=resolved_canonical,
        ides=selected_ides,
        dry_run=dry_run,
        uninstall=uninstall,
    )

    for ide_name in selected_ides:
        for kind, asset_name, source_path in assets:
            asset_dir = _resolve_ide_asset_dir(
                ide_name, kind, normalized_scope, resolved_root, resolved_home
            )

            # Codex define custom subagents via arquivos TOML em .codex/agents/*.toml.
            if ide_name == "codex" and kind == "agent":
                toml_name, toml_content = render_codex_agent_toml(source_path)
                dest_path = asset_dir / toml_name
                if uninstall:
                    _process_generated_file_uninstall(
                        report=report,
                        ide_name=ide_name,
                        kind=kind,
                        asset_name=toml_name,
                        source_path=source_path,
                        dest_path=dest_path,
                        dry_run=dry_run,
                    )
                else:
                    _process_generated_file_install(
                        report=report,
                        ide_name=ide_name,
                        kind=kind,
                        asset_name=toml_name,
                        source_path=source_path,
                        dest_path=dest_path,
                        content=toml_content,
                        dry_run=dry_run,
                        force=force,
                    )
                continue

            dest_path = asset_dir / asset_name

            if uninstall:
                _process_uninstall(
                    report=report,
                    ide_name=ide_name,
                    kind=kind,
                    asset_name=asset_name,
                    source_path=source_path,
                    dest_path=dest_path,
                    canonical_dir=resolved_canonical,
                    dry_run=dry_run,
                )
            else:
                _process_install(
                    report=report,
                    ide_name=ide_name,
                    kind=kind,
                    asset_name=asset_name,
                    source_path=source_path,
                    dest_path=dest_path,
                    canonical_dir=resolved_canonical,
                    scope=normalized_scope,
                    target_root=resolved_root,
                    dry_run=dry_run,
                    force=force,
                )

    return report


def _process_install(
    *,
    report: InstallReport,
    ide_name: str,
    kind: str,
    asset_name: str,
    source_path: Path,
    dest_path: Path,
    canonical_dir: Path,
    scope: str,
    target_root: Path,
    dry_run: bool,
    force: bool,
) -> None:
    """Processa a instalação idempotente de um único symlink."""
    link_target = _compute_link_target(source_path, dest_path, scope, target_root)

    if dest_path.is_symlink():
        try:
            current_resolved = dest_path.resolve(strict=False)
        except OSError:
            current_resolved = None

        if current_resolved == source_path.resolve():
            report.skipped.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="skipped",
                    reason="Symlink já aponta para o artefato canônico atual.",
                )
            )
            return

        if _symlink_points_to_canonical(dest_path, canonical_dir) or force:
            if not dry_run:
                dest_path.unlink()
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(link_target, dest_path, target_is_directory=(kind == "skill"))
            report.updated.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="updated",
                    reason="Symlink atualizado para o destino canônico atual.",
                )
            )
            return

        report.conflicts.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="conflict",
                reason="Symlink existente aponta para origem externa; use --force para substituir.",
            )
        )
        return

    if dest_path.exists():
        if not force:
            report.conflicts.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="conflict",
                    reason="Arquivo ou diretório real do usuário já existe; use --force para substituir.",
                )
            )
            return

        if not dry_run:
            _remove_existing_path(dest_path)
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(link_target, dest_path, target_is_directory=(kind == "skill"))
        report.updated.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="updated",
                reason="Destino substituído por symlink mediante --force.",
            )
        )
        return

    if not dry_run:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(link_target, dest_path, target_is_directory=(kind == "skill"))
    report.created.append(
        LinkAction(
            ide=ide_name,
            kind=kind,
            name=asset_name,
            source=source_path,
            destination=dest_path,
            status="created",
            reason="Symlink criado com sucesso.",
        )
    )


def _process_uninstall(
    *,
    report: InstallReport,
    ide_name: str,
    kind: str,
    asset_name: str,
    source_path: Path,
    dest_path: Path,
    canonical_dir: Path,
    dry_run: bool,
) -> None:
    """Remove exclusivamente symlinks gerenciados pelo CodeSteer Reforge, preservando arquivos reais."""
    if dest_path.is_symlink():
        if _symlink_points_to_canonical(dest_path, canonical_dir):
            if not dry_run:
                dest_path.unlink()
            report.removed.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="removed",
                    reason="Symlink gerenciado pelo CodeSteer Reforge removido.",
                )
            )
            return

        report.skipped.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="skipped",
                reason="Symlink externo preservado (não aponta para .reforge/).",
            )
        )
        return

    if dest_path.exists():
        report.skipped.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="skipped",
                reason="Arquivo ou diretório real do usuário preservado.",
            )
        )
        return

    report.skipped.append(
        LinkAction(
            ide=ide_name,
            kind=kind,
            name=asset_name,
            source=source_path,
            destination=dest_path,
            status="skipped",
            reason="Symlink não instalado.",
        )
    )


def _process_generated_file_install(
    *,
    report: InstallReport,
    ide_name: str,
    kind: str,
    asset_name: str,
    source_path: Path,
    dest_path: Path,
    content: str,
    dry_run: bool,
    force: bool,
) -> None:
    """Processa a instalação idempotente de arquivo gerado (ex.: subagente TOML do Codex)."""
    if dest_path.is_symlink():
        if not force:
            report.conflicts.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="conflict",
                    reason="Symlink existente no destino; use --force para substituir.",
                )
            )
            return

        if not dry_run:
            dest_path.unlink()
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_text(content, encoding="utf-8")
        report.updated.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="updated",
                reason="Symlink substituído por arquivo TOML do Codex mediante --force.",
            )
        )
        return

    if dest_path.exists():
        if dest_path.is_dir():
            if not force:
                report.conflicts.append(
                    LinkAction(
                        ide=ide_name,
                        kind=kind,
                        name=asset_name,
                        source=source_path,
                        destination=dest_path,
                        status="conflict",
                        reason="Diretório real do usuário já existe; use --force para substituir.",
                    )
                )
                return

            if not dry_run:
                _remove_existing_path(dest_path)
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_text(content, encoding="utf-8")
            report.updated.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="updated",
                    reason="Diretório substituído por arquivo TOML do Codex mediante --force.",
                )
            )
            return

        try:
            existing_text = dest_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            existing_text = None

        if existing_text == content:
            report.skipped.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="skipped",
                    reason="Arquivo TOML do Codex já está atualizado.",
                )
            )
            return

        is_managed = _is_managed_codex_agent_file(dest_path)
        if is_managed or force:
            if not dry_run:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_text(content, encoding="utf-8")
            report.updated.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="updated",
                    reason=(
                        "Arquivo TOML do Codex atualizado a partir do artefato canônico."
                        if is_managed
                        else "Destino substituído por arquivo TOML do Codex mediante --force."
                    ),
                )
            )
            return

        report.conflicts.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="conflict",
                reason="Arquivo real do usuário já existe; use --force para substituir.",
            )
        )
        return

    if not dry_run:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_text(content, encoding="utf-8")
    report.created.append(
        LinkAction(
            ide=ide_name,
            kind=kind,
            name=asset_name,
            source=source_path,
            destination=dest_path,
            status="created",
            reason="Arquivo TOML de subagente do Codex gerado com sucesso.",
        )
    )


def _process_generated_file_uninstall(
    *,
    report: InstallReport,
    ide_name: str,
    kind: str,
    asset_name: str,
    source_path: Path,
    dest_path: Path,
    dry_run: bool,
) -> None:
    """Remove exclusivamente arquivos TOML gerenciados pelo CodeSteer Reforge, preservando arquivos reais."""
    if dest_path.is_symlink():
        report.skipped.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="skipped",
                reason="Symlink externo preservado.",
            )
        )
        return

    if dest_path.is_file():
        if _is_managed_codex_agent_file(dest_path):
            if not dry_run:
                dest_path.unlink()
            report.removed.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="removed",
                    reason="Arquivo TOML gerenciado pelo CodeSteer Reforge removido.",
                )
            )
            return

        report.skipped.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="skipped",
                reason="Arquivo real do usuário preservado.",
            )
        )
        return

    if dest_path.exists():
        report.skipped.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="skipped",
                reason="Diretório real do usuário preservado.",
            )
        )
        return

    report.skipped.append(
        LinkAction(
            ide=ide_name,
            kind=kind,
            name=asset_name,
            source=source_path,
            destination=dest_path,
            status="skipped",
            reason="Arquivo TOML não instalado.",
        )
    )

