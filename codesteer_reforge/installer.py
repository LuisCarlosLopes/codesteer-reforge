"""Instalador multi-IDE via symlinks (com fallback gerenciado no Windows) e formatos nativos por IDE."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import tomllib
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from codesteer_reforge.paths import get_canonical_reforge_dir
from scripts._platform import strip_windows_extended_prefix

SUPPORTED_IDES: tuple[str, ...] = (
    "cursor",
    "claude",
    "antigravity",
    "copilot",
    "kiro",
    "codex",
)
VALID_SCOPES: tuple[str, ...] = ("project", "global")

# Prefixos identificadores gravados em arquivos gerados pelo CodeSteer Reforge para update/uninstall seguro.
CODEX_MANAGED_HEADER_PREFIX: str = "# Managed by codesteer-reforge"
MANAGED_HTML_COMMENT_PREFIX: str = "<!-- Managed by codesteer-reforge"
CLAUDE_READONLY_DISALLOWED_TOOLS: str = "Write, Edit, MultiEdit"

# Manifesto interno criado apenas quando o fallback de cópia gerenciada (ex.: Windows sem symlink) é usado.
MANAGED_COPY_MANIFEST_FILENAME: str = ".codesteer-reforge-manifest.json"

# Códigos WinError / errno típicos quando o SO nega criação de symlink sem privilégios elevados.
_WINDOWS_SYMLINK_FALLBACK_WINERRORS: frozenset[int] = frozenset({1, 50, 1307, 1314})
_POSIX_SYMLINK_FALLBACK_ERRNOS: frozenset[int] = frozenset(
    code
    for code in (
        getattr(errno, "EPERM", None),
        getattr(errno, "EACCES", None),
        getattr(errno, "ENOTSUP", None),
        getattr(errno, "EOPNOTSUPP", None),
    )
    if code is not None
)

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
        raw_target = Path(strip_windows_extended_prefix(os.readlink(link_path)))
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
        try:
            rel_target = os.path.relpath(resolved_source, start=destination.parent)
            return Path(rel_target)
        except ValueError:
            # No Windows, drives distintos (ex.: C: vs D:) exigem destino absoluto.
            return resolved_source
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


def _parse_canonical_agent_markdown(agent_md_path: Path) -> tuple[dict[str, Any], str]:
    """Extrai frontmatter YAML e corpo Markdown normalizado (LF) de um subagente canônico."""
    raw_text = agent_md_path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    frontmatter: dict[str, Any] = {}
    body = raw_text.strip()

    match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw_text, re.DOTALL)
    if match is not None:
        parsed_fm = yaml.safe_load(match.group(1))
        if isinstance(parsed_fm, dict):
            frontmatter = parsed_fm
        body = match.group(2).strip()

    return frontmatter, body


def _yaml_scalar_line(key: str, value: str) -> str:
    """Formata um campo escalar YAML seguro em uma linha sem quebra inesperada."""
    dumped = yaml.safe_dump(
        {key: value},
        allow_unicode=True,
        sort_keys=False,
        width=10000,
    ).strip()
    return dumped


def render_codex_agent_toml(agent_md_path: Path) -> tuple[str, str]:
    """Converte um subagente Markdown canônico (.reforge/agents/*.md) para TOML do Codex.

    Segue o schema oficial de custom agents do Codex (`name`, `description`,
    `sandbox_mode = "read-only"` quando `readonly: true` e `developer_instructions`),
    validando o resultado com `tomllib.loads()`.
    """
    frontmatter, body = _parse_canonical_agent_markdown(agent_md_path)
    agent_name = str(frontmatter.get("name") or agent_md_path.stem).strip()
    description = str(
        frontmatter.get("description")
        or f"Subagente canônico {agent_name} do CodeSteer Reforge."
    ).strip()
    is_readonly = frontmatter.get("readonly") is True

    header = (
        f"{CODEX_MANAGED_HEADER_PREFIX} "
        f"(source: {agent_md_path.name}) — não edite manualmente."
    )
    lines = [
        header,
        f"name = {json.dumps(agent_name, ensure_ascii=False)}",
        f"description = {json.dumps(description, ensure_ascii=False)}",
    ]
    if is_readonly:
        lines.append('sandbox_mode = "read-only"')
    lines.append(f"developer_instructions = {_format_toml_multiline_basic_string(body)}")
    rendered = "\n".join(lines) + "\n"

    # Garante determinismo e validade sintática do TOML gerado via stdlib tomllib.
    parsed = tomllib.loads(rendered)
    if parsed.get("name") != agent_name or parsed.get("description") != description:
        raise ValueError(f"Falha ao validar TOML gerado para subagente Codex: {agent_md_path}")
    if is_readonly and parsed.get("sandbox_mode") != "read-only":
        raise ValueError(f"sandbox_mode read-only ausente no TOML do Codex: {agent_md_path}")

    return f"{agent_md_path.stem}.toml", rendered


def render_claude_agent_markdown(agent_md_path: Path) -> tuple[str, str]:
    """Gera o subagente nativo do Claude Code (.claude/agents/<name>.md) com disallowedTools read-only."""
    frontmatter, body = _parse_canonical_agent_markdown(agent_md_path)
    agent_name = str(frontmatter.get("name") or agent_md_path.stem).strip()
    description = str(
        frontmatter.get("description")
        or f"Subagente canônico {agent_name} do CodeSteer Reforge."
    ).strip()
    is_readonly = frontmatter.get("readonly") is True

    fm_lines = [
        "---",
        _yaml_scalar_line("name", agent_name),
        _yaml_scalar_line("description", description),
    ]
    if is_readonly:
        fm_lines.append(f"disallowedTools: {CLAUDE_READONLY_DISALLOWED_TOOLS}")
    fm_lines.append("---")

    marker = (
        f"{MANAGED_HTML_COMMENT_PREFIX} "
        f"(source: {agent_md_path.name}) — não edite manualmente. -->"
    )
    rendered = "\n".join(fm_lines) + f"\n{marker}\n\n{body}\n"
    return f"{agent_md_path.stem}.md", rendered


def render_copilot_agent_markdown(agent_md_path: Path) -> tuple[str, str]:
    """Gera o agente customizado nativo do GitHub Copilot (<name>.agent.md) com ferramentas read-only."""
    frontmatter, body = _parse_canonical_agent_markdown(agent_md_path)
    agent_name = str(frontmatter.get("name") or agent_md_path.stem).strip()
    description = str(
        frontmatter.get("description")
        or f"Agente canônico {agent_name} do CodeSteer Reforge."
    ).strip()
    is_readonly = frontmatter.get("readonly") is True

    fm_lines = [
        "---",
        _yaml_scalar_line("name", agent_name),
        _yaml_scalar_line("description", description),
    ]
    if is_readonly:
        fm_lines.append('tools: ["read", "search"]')
    fm_lines.append("---")

    marker = (
        f"{MANAGED_HTML_COMMENT_PREFIX} "
        f"(source: {agent_md_path.name}) — não edite manualmente. -->"
    )
    rendered = "\n".join(fm_lines) + f"\n{marker}\n\n{body}\n"
    return f"{agent_md_path.stem}.agent.md", rendered


def render_kiro_agent_json(agent_md_path: Path) -> tuple[str, str]:
    """Gera o agente nativo do Kiro (.kiro/agents/<name>.json) em JSON válido e read-only."""
    frontmatter, body = _parse_canonical_agent_markdown(agent_md_path)
    agent_name = str(frontmatter.get("name") or agent_md_path.stem).strip()
    description = str(
        frontmatter.get("description")
        or f"Agente canônico {agent_name} do CodeSteer Reforge."
    ).strip()
    is_readonly = frontmatter.get("readonly") is True

    payload: dict[str, Any] = {
        "name": agent_name,
        "description": description,
        "prompt": body,
        "tools": ["read"] if is_readonly else ["read", "write"],
        "managed_by": "codesteer-reforge",
    }
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    # Valida determinismo e sintaxe JSON antes de persistir.
    parsed = json.loads(rendered)
    if parsed.get("name") != agent_name or parsed.get("managed_by") != "codesteer-reforge":
        raise ValueError(f"Falha ao validar JSON gerado para agente Kiro: {agent_md_path}")

    return f"{agent_md_path.stem}.json", rendered


def render_antigravity_judge_skill_markdown(agent_md_path: Path) -> tuple[str, str]:
    """Gera skill invocável em contexto limpo para um juiz read-only no Antigravity (<skill_dir>/<name>/SKILL.md)."""
    frontmatter, body = _parse_canonical_agent_markdown(agent_md_path)
    agent_name = str(frontmatter.get("name") or agent_md_path.stem).strip()
    description = str(
        frontmatter.get("description")
        or f"Juiz adversarial 100% read-only {agent_name} do CodeSteer Reforge."
    ).strip()

    fm_lines = [
        "---",
        _yaml_scalar_line("name", agent_name),
        _yaml_scalar_line("description", description),
        "---",
    ]
    marker = (
        f"{MANAGED_HTML_COMMENT_PREFIX} "
        f"(source: {agent_md_path.name}; target: antigravity-judge-skill) — não edite manualmente. -->"
    )
    rendered = "\n".join(fm_lines) + f"\n{marker}\n\n{body}\n"
    return agent_md_path.stem, rendered


def is_managed_generated_file(path: Path, file_format: str) -> bool:
    """Verifica se um arquivo gerado (toml, markdown ou json) é gerenciado pelo CodeSteer Reforge."""
    if not path.is_file() or path.is_symlink():
        return False
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False

    if file_format == "toml":
        lines = raw_text.splitlines()
        return bool(lines) and lines[0].startswith(CODEX_MANAGED_HEADER_PREFIX)

    if file_format == "json":
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            return False
        return isinstance(parsed, dict) and parsed.get("managed_by") == "codesteer-reforge"

    if file_format == "markdown":
        head_lines = raw_text.splitlines()[:40]
        return any(
            line.strip().startswith(MANAGED_HTML_COMMENT_PREFIX)
            or line.strip().startswith(CODEX_MANAGED_HEADER_PREFIX)
            for line in head_lines
        )

    return False


def _is_managed_codex_agent_file(path: Path) -> bool:
    """Verifica se um arquivo TOML existente foi gerado e é gerenciado pelo CodeSteer Reforge."""
    return is_managed_generated_file(path, "toml")


def _remove_existing_path(path: Path) -> None:
    """Remove arquivo, symlink ou diretório existente quando autorizado por force=True ou uninstall."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _is_symlink_privilege_or_unsupported_error(exc: OSError) -> bool:
    """Identifica erros de privilégio ou falta de suporte a symlink (ex.: Windows WinError 1314)."""
    if getattr(exc, "winerror", None) in _WINDOWS_SYMLINK_FALLBACK_WINERRORS:
        return True
    if isinstance(exc, PermissionError):
        return True
    if exc.errno in _POSIX_SYMLINK_FALLBACK_ERRNOS:
        return True
    return False


def _compute_asset_sha256(path: Path) -> str:
    """Calcula hash SHA-256 determinístico de um arquivo ou diretório de skill independente do SO."""
    digest = hashlib.sha256()
    if path.is_file():
        digest.update(b"file\0")
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    if path.is_dir():
        digest.update(b"dir\0")
        for entry in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
            rel = entry.relative_to(path).as_posix().encode("utf-8")
            if entry.is_dir():
                digest.update(b"d\0" + rel + b"\0")
            elif entry.is_file():
                digest.update(b"f\0" + rel + b"\0")
                with entry.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(65536), b""):
                        digest.update(chunk)
        return digest.hexdigest()

    return ""


def _load_managed_manifest(asset_dir: Path) -> dict[str, dict[str, Any]]:
    """Carrega entradas de cópias gerenciadas do manifesto local (quando o fallback foi usado)."""
    manifest_path = asset_dir / MANAGED_COPY_MANIFEST_FILENAME
    if not manifest_path.is_file():
        return {}
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, dict):
        return {}
    return {
        str(key): value
        for key, value in entries.items()
        if isinstance(value, dict)
    }


def _save_managed_manifest(asset_dir: Path, entries: dict[str, dict[str, Any]]) -> None:
    """Persiste ou remove o manifesto de cópias gerenciadas com LF fixo."""
    manifest_path = asset_dir / MANAGED_COPY_MANIFEST_FILENAME
    if not entries:
        if manifest_path.is_file():
            manifest_path.unlink()
        return
    asset_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "managed_by": "codesteer-reforge",
        "entries": dict(sorted(entries.items())),
    }
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _install_managed_copy(
    source_path: Path,
    dest_path: Path,
    kind: str,
    asset_name: str,
) -> str:
    """Copia o ativo canônico para dest_path e registra seu SHA-256 no manifesto local."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if source_path.is_dir():
        shutil.copytree(source_path, dest_path)
    else:
        shutil.copy2(source_path, dest_path)

    entries = _load_managed_manifest(dest_path.parent)
    entries[asset_name] = {
        "kind": kind,
        "source": str(source_path.resolve()),
        "sha256": _compute_asset_sha256(dest_path),
    }
    _save_managed_manifest(dest_path.parent, entries)
    return "copy"


def _materialize_link_or_copy(
    *,
    source_path: Path,
    dest_path: Path,
    link_target: Path,
    kind: str,
    asset_name: str,
    copy_mode: bool,
) -> str:
    """Cria symlink preferencialmente e aplica fallback automático para cópia gerenciada no Windows."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if copy_mode:
        return _install_managed_copy(source_path, dest_path, kind, asset_name)

    try:
        os.symlink(link_target, dest_path, target_is_directory=(kind == "skill"))
    except OSError as exc:
        if _is_symlink_privilege_or_unsupported_error(exc):
            return _install_managed_copy(source_path, dest_path, kind, asset_name)
        raise

    entries = _load_managed_manifest(dest_path.parent)
    if asset_name in entries:
        entries.pop(asset_name, None)
        _save_managed_manifest(dest_path.parent, entries)
    return "symlink"


def install_reforge_assets(
    ide: str | Sequence[str] = "all",
    scope: str = "project",
    target_root: Path | None = None,
    *,
    dry_run: bool = False,
    uninstall: bool = False,
    force: bool = False,
    copy_mode: bool = False,
    canonical_dir: Path | None = None,
    home_dir: Path | None = None,
) -> InstallReport:
    """Cria, atualiza ou remove skills e subagentes de .reforge/ para as IDEs/harnesses suportados.

    A operação é estritamente idempotente e compatível com Linux, Windows e macOS:
    - Skills em todas as IDEs usam symlink (com fallback automático para cópia gerenciada por
      SHA-256 no Windows sem privilégio de symlink ou quando `copy_mode=True`).
    - Subagentes read-only são materializados no formato nativo de cada IDE:
      - Cursor: symlink/cópia em `.cursor/agents/<name>.md` (`readonly: true` canônico);
      - Claude Code: `.claude/agents/<name>.md` gerado com `disallowedTools: Write, Edit, MultiEdit`;
      - GitHub Copilot: `.github/agents/<name>.agent.md` (ou `~/.copilot/agents/`) gerado;
      - Codex: `.codex/agents/<name>.toml` gerado com `sandbox_mode = "read-only"`;
      - Kiro: `.kiro/agents/<name>.json` gerado com `tools: ["read"]`;
      - Antigravity: `.agent/agents/<name>.md` + skill invocável em `.agent/skills/<name>/SKILL.md`.
    - Nunca sobrescreve arquivos reais do usuário sem `force=True`, e `--uninstall` remove apenas
      ativos gerenciados pelo CodeSteer Reforge.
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

            # Formatos nativos gerados para subagentes por IDE.
            if kind == "agent" and ide_name in {"codex", "claude", "copilot", "kiro"}:
                if ide_name == "codex":
                    gen_name, gen_content = render_codex_agent_toml(source_path)
                    file_format = "toml"
                    file_label = "arquivo TOML do Codex"
                elif ide_name == "claude":
                    gen_name, gen_content = render_claude_agent_markdown(source_path)
                    file_format = "markdown"
                    file_label = "agente read-only do Claude Code"
                elif ide_name == "copilot":
                    gen_name, gen_content = render_copilot_agent_markdown(source_path)
                    file_format = "markdown"
                    file_label = "agente .agent.md do GitHub Copilot"
                else:
                    gen_name, gen_content = render_kiro_agent_json(source_path)
                    file_format = "json"
                    file_label = "agente JSON do Kiro"

                dest_path = asset_dir / gen_name
                if uninstall:
                    _process_generated_file_uninstall(
                        report=report,
                        ide_name=ide_name,
                        kind=kind,
                        asset_name=gen_name,
                        source_path=source_path,
                        dest_path=dest_path,
                        file_format=file_format,
                        file_label=file_label,
                        dry_run=dry_run,
                    )
                else:
                    _process_generated_file_install(
                        report=report,
                        ide_name=ide_name,
                        kind=kind,
                        asset_name=gen_name,
                        source_path=source_path,
                        dest_path=dest_path,
                        content=gen_content,
                        file_format=file_format,
                        file_label=file_label,
                        canonical_dir=resolved_canonical,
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
                    copy_mode=copy_mode,
                )

            # Antigravity também expõe os 2 juízes como skills invocáveis em contexto limpo.
            if ide_name == "antigravity" and kind == "agent":
                skill_base_dir = _resolve_ide_asset_dir(
                    ide_name, "skill", normalized_scope, resolved_root, resolved_home
                )
                judge_slug, judge_skill_content = render_antigravity_judge_skill_markdown(
                    source_path
                )
                judge_skill_dest = skill_base_dir / judge_slug / "SKILL.md"
                if uninstall:
                    _process_generated_file_uninstall(
                        report=report,
                        ide_name=ide_name,
                        kind="agent_skill",
                        asset_name=f"{judge_slug}/SKILL.md",
                        source_path=source_path,
                        dest_path=judge_skill_dest,
                        file_format="markdown",
                        file_label="skill de juiz do Antigravity",
                        dry_run=dry_run,
                        cleanup_empty_parent=True,
                    )
                else:
                    _process_generated_file_install(
                        report=report,
                        ide_name=ide_name,
                        kind="agent_skill",
                        asset_name=f"{judge_slug}/SKILL.md",
                        source_path=source_path,
                        dest_path=judge_skill_dest,
                        content=judge_skill_content,
                        file_format="markdown",
                        file_label="skill de juiz do Antigravity",
                        canonical_dir=resolved_canonical,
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
    copy_mode: bool = False,
) -> None:
    """Processa a instalação idempotente de um symlink (ou cópia gerenciada em fallback/copy_mode)."""
    link_target = _compute_link_target(source_path, dest_path, scope, target_root)

    if dest_path.is_symlink():
        try:
            current_resolved = dest_path.resolve(strict=False)
        except OSError:
            current_resolved = None

        if not copy_mode and current_resolved == source_path.resolve():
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
            mode = "copy" if copy_mode else "symlink"
            if not dry_run:
                dest_path.unlink()
                mode = _materialize_link_or_copy(
                    source_path=source_path,
                    dest_path=dest_path,
                    link_target=link_target,
                    kind=kind,
                    asset_name=asset_name,
                    copy_mode=copy_mode,
                )
            report.updated.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="updated",
                    reason=(
                        "Symlink substituído por cópia gerenciada atualizada."
                        if mode == "copy"
                        else "Symlink atualizado para o destino canônico atual."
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
                reason="Symlink existente aponta para origem externa; use --force para substituir.",
            )
        )
        return

    if dest_path.exists():
        manifest_entries = _load_managed_manifest(dest_path.parent)
        manifest_entry = manifest_entries.get(asset_name)
        if manifest_entry is not None:
            current_hash = _compute_asset_sha256(dest_path)
            source_hash = _compute_asset_sha256(source_path)
            recorded_hash = manifest_entry.get("sha256")

            if current_hash == source_hash:
                report.skipped.append(
                    LinkAction(
                        ide=ide_name,
                        kind=kind,
                        name=asset_name,
                        source=source_path,
                        destination=dest_path,
                        status="skipped",
                        reason="Cópia gerenciada já está atualizada.",
                    )
                )
                return

            if current_hash == recorded_hash or force:
                if not dry_run:
                    _remove_existing_path(dest_path)
                    _materialize_link_or_copy(
                        source_path=source_path,
                        dest_path=dest_path,
                        link_target=link_target,
                        kind=kind,
                        asset_name=asset_name,
                        copy_mode=copy_mode,
                    )
                report.updated.append(
                    LinkAction(
                        ide=ide_name,
                        kind=kind,
                        name=asset_name,
                        source=source_path,
                        destination=dest_path,
                        status="updated",
                        reason=(
                            "Cópia gerenciada atualizada a partir do artefato canônico."
                            if current_hash == recorded_hash
                            else "Cópia modificada substituída mediante --force."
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
                    reason=(
                        "Cópia gerenciada foi modificada localmente pelo usuário; "
                        "use --force para substituir."
                    ),
                )
            )
            return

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

        mode = "copy" if copy_mode else "symlink"
        if not dry_run:
            _remove_existing_path(dest_path)
            mode = _materialize_link_or_copy(
                source_path=source_path,
                dest_path=dest_path,
                link_target=link_target,
                kind=kind,
                asset_name=asset_name,
                copy_mode=copy_mode,
            )
        report.updated.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="updated",
                reason=(
                    "Destino substituído por cópia gerenciada mediante --force."
                    if mode == "copy"
                    else "Destino substituído por symlink mediante --force."
                ),
            )
        )
        return

    mode = "copy" if copy_mode else "symlink"
    if not dry_run:
        mode = _materialize_link_or_copy(
            source_path=source_path,
            dest_path=dest_path,
            link_target=link_target,
            kind=kind,
            asset_name=asset_name,
            copy_mode=copy_mode,
        )
    report.created.append(
        LinkAction(
            ide=ide_name,
            kind=kind,
            name=asset_name,
            source=source_path,
            destination=dest_path,
            status="created",
            reason=(
                "Cópia gerenciada criada com sucesso (fallback sem privilégio de symlink ou --copy)."
                if mode == "copy"
                else "Symlink criado com sucesso."
            ),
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
    """Remove exclusivamente symlinks e cópias gerenciadas pelo CodeSteer Reforge, preservando arquivos reais."""
    if dest_path.is_symlink():
        if _symlink_points_to_canonical(dest_path, canonical_dir):
            if not dry_run:
                dest_path.unlink()
                entries = _load_managed_manifest(dest_path.parent)
                if asset_name in entries:
                    entries.pop(asset_name, None)
                    _save_managed_manifest(dest_path.parent, entries)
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
        entries = _load_managed_manifest(dest_path.parent)
        manifest_entry = entries.get(asset_name)
        if manifest_entry is not None:
            if _compute_asset_sha256(dest_path) == manifest_entry.get("sha256"):
                if not dry_run:
                    _remove_existing_path(dest_path)
                    entries.pop(asset_name, None)
                    _save_managed_manifest(dest_path.parent, entries)
                report.removed.append(
                    LinkAction(
                        ide=ide_name,
                        kind=kind,
                        name=asset_name,
                        source=source_path,
                        destination=dest_path,
                        status="removed",
                        reason="Cópia gerenciada pelo CodeSteer Reforge removida.",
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
                    reason="Cópia modificada localmente pelo usuário preservada.",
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
    file_format: str,
    file_label: str,
    canonical_dir: Path,
    dry_run: bool,
    force: bool,
) -> None:
    """Processa a instalação idempotente de arquivo gerado (TOML, Markdown ou JSON) por IDE."""
    if dest_path.is_symlink():
        is_canonical_symlink = _symlink_points_to_canonical(dest_path, canonical_dir)
        if not is_canonical_symlink and not force:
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
            dest_path.write_text(content, encoding="utf-8", newline="\n")
        report.updated.append(
            LinkAction(
                ide=ide_name,
                kind=kind,
                name=asset_name,
                source=source_path,
                destination=dest_path,
                status="updated",
                reason=(
                    f"Symlink canônico migrado para {file_label}."
                    if is_canonical_symlink
                    else f"Symlink substituído por {file_label} mediante --force."
                ),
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
                dest_path.write_text(content, encoding="utf-8", newline="\n")
            report.updated.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="updated",
                    reason=f"Diretório substituído por {file_label} mediante --force.",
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
                    reason=f"{file_label.capitalize()} já está atualizado.",
                )
            )
            return

        is_managed = is_managed_generated_file(dest_path, file_format)
        if is_managed or force:
            if not dry_run:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_text(content, encoding="utf-8", newline="\n")
            report.updated.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="updated",
                    reason=(
                        f"{file_label.capitalize()} atualizado a partir do artefato canônico."
                        if is_managed
                        else f"Destino substituído por {file_label} mediante --force."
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
        dest_path.write_text(content, encoding="utf-8", newline="\n")
    report.created.append(
        LinkAction(
            ide=ide_name,
            kind=kind,
            name=asset_name,
            source=source_path,
            destination=dest_path,
            status="created",
            reason=f"{file_label.capitalize()} gerado com sucesso.",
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
    file_format: str,
    file_label: str,
    dry_run: bool,
    cleanup_empty_parent: bool = False,
) -> None:
    """Remove exclusivamente arquivos gerados pelo CodeSteer Reforge, preservando arquivos reais."""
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
        if is_managed_generated_file(dest_path, file_format):
            if not dry_run:
                dest_path.unlink()
                if cleanup_empty_parent:
                    with suppress(OSError):
                        if dest_path.parent.is_dir() and not any(dest_path.parent.iterdir()):
                            dest_path.parent.rmdir()
            report.removed.append(
                LinkAction(
                    ide=ide_name,
                    kind=kind,
                    name=asset_name,
                    source=source_path,
                    destination=dest_path,
                    status="removed",
                    reason=f"{file_label.capitalize()} gerenciado pelo CodeSteer Reforge removido.",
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
            reason=f"{file_label.capitalize()} não instalado.",
        )
    )

