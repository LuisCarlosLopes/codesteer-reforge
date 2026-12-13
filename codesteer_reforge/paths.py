"""Resolução robusta de caminhos do pacote, schemas, artefatos canônicos e diretórios .reforge."""

from __future__ import annotations

import importlib.resources
import re
from pathlib import Path

REFORGE_DIRNAME: str = ".reforge"
MODULES_DIRNAME: str = "modules"
KLM_BUDGET_REL_PATH: Path = Path("reimagine") / "klm-budget.yaml"
MODULE_SLUG_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
RESERVED_MODULE_NAMES: frozenset[str] = frozenset(
    {
        "discovery",
        "reimagine",
        "prototype",
        "verification",
        "handoff",
        "staging",
        "modules",
        "skills",
        "agents",
    }
)
# Nomes reservados de dispositivo do Windows que falham ao criar diretórios em NTFS/FAT.
WINDOWS_RESERVED_MODULE_NAMES: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)


def validate_module_slug(module: str) -> str:
    """Valida e normaliza o slug de um módulo para isolamento seguro em .reforge/modules/<slug>/."""
    slug = module.strip()
    if not slug or not MODULE_SLUG_PATTERN.match(slug):
        raise ValueError(
            f"Slug de módulo inválido '{module}'. "
            "Use apenas letras minúsculas, números, '-' ou '_' (1 a 64 caracteres, começando por letra/número)."
        )
    if slug in RESERVED_MODULE_NAMES or slug in WINDOWS_RESERVED_MODULE_NAMES:
        raise ValueError(
            f"Slug de módulo reservado '{slug}'. Escolha um nome de domínio/módulo (ex.: billing, order-release)."
        )
    return slug


def get_repo_root() -> Path:
    """Retorna a raiz do repositório git do CodeSteer Reforge ou o diretório pai do pacote."""
    package_dir = Path(__file__).resolve().parent
    candidate_root = package_dir.parent
    if (candidate_root / "pyproject.toml").is_file() or (candidate_root / "schemas").is_dir():
        return candidate_root
    return package_dir


def _resolve_package_resource(repo_subdir: str, bundled_subdir: str, label: str) -> Path:
    """Resolve um diretório de recursos primeiro na raiz do repo e depois no wheel empacotado."""
    package_dir = Path(__file__).resolve().parent
    candidates: list[Path] = [
        package_dir.parent / repo_subdir,
        package_dir / bundled_subdir,
    ]

    for candidate in candidates:
        if candidate.is_dir():
            return candidate.resolve()

    try:
        resource = importlib.resources.files("codesteer_reforge").joinpath(bundled_subdir)
        resource_path = Path(str(resource))
        if resource_path.is_dir():
            return resource_path.resolve()
    except (ModuleNotFoundError, TypeError, OSError):
        pass

    raise FileNotFoundError(
        f"Não foi possível localizar o diretório de {label} "
        f"('{repo_subdir}/' na raiz do repositório ou '{bundled_subdir}/' no pacote)."
    )


def get_schemas_dir() -> Path:
    """Retorna o diretório contendo os contratos JSON Schema Draft 2020-12."""
    return _resolve_package_resource(
        repo_subdir="schemas",
        bundled_subdir="bundled_schemas",
        label="schemas JSON",
    )


def get_canonical_reforge_dir() -> Path:
    """Retorna o diretório canônico (.reforge/) contendo skills/ e agents/ para distribuição multi-IDE."""
    package_dir = Path(__file__).resolve().parent
    candidates: list[Path] = [
        package_dir.parent / ".reforge",
        package_dir / "bundled_reforge",
    ]
    for candidate in candidates:
        if (candidate / "skills").is_dir() and (candidate / "agents").is_dir():
            return candidate.resolve()

    try:
        resource = importlib.resources.files("codesteer_reforge").joinpath("bundled_reforge")
        resource_path = Path(str(resource))
        if (resource_path / "skills").is_dir() and (resource_path / "agents").is_dir():
            return resource_path.resolve()
    except (ModuleNotFoundError, TypeError, OSError):
        pass

    raise FileNotFoundError(
        "Não foi possível localizar o diretório de artefatos canônicos (.reforge/ com skills/ e agents/ "
        "na raiz do repositório ou bundled_reforge/ no pacote)."
    )


def get_evals_dir() -> Path:
    """Retorna o diretório da suíte de calibração determinística (evals/)."""
    return _resolve_package_resource(
        repo_subdir="evals",
        bundled_subdir="bundled_evals",
        label="casos de avaliação (evals)",
    )


def resolve_reforge_dir(target: Path, module: str | None = None) -> Path:
    """Resolve o diretório de artefatos Reforge a partir de um repositório, pasta direta ou módulo.

    - Sem `module`: aceita tanto o caminho do repositório legado (`<target>/.reforge`) quanto
      um diretório de artefatos standalone que já contenha `state.json`, `discovery/` ou
      `reimagine/` (como `examples/order-release-reforge/` ou `evals/cases/.../`).
    - Com `module`: resolve o diretório isolado `<target>/.reforge/modules/<slug>/`,
      permitindo modernizar múltiplos módulos em paralelo sem colisão de estado.
    """
    resolved = target.expanduser().resolve()

    if module is not None:
        slug = validate_module_slug(module)
        base_reforge = resolved if resolved.name == REFORGE_DIRNAME else (resolved / REFORGE_DIRNAME)
        module_dir = (base_reforge / MODULES_DIRNAME / slug).resolve()
        if not module_dir.is_relative_to(base_reforge.resolve()):
            raise ValueError(f"Caminho de módulo inválido fora de .reforge/: {module_dir}")
        return module_dir

    if resolved.name == REFORGE_DIRNAME:
        return resolved

    if (
        (resolved / "state.json").is_file()
        or (resolved / "discovery").is_dir()
        or (resolved / "reimagine").is_dir()
    ):
        return resolved

    return resolved / REFORGE_DIRNAME


def list_reforge_modules(target: Path) -> list[tuple[str, Path]]:
    """Lista ordenadamente os módulos inicializados em <target>/.reforge/modules/."""
    resolved = target.expanduser().resolve()
    base_reforge = resolved if resolved.name == REFORGE_DIRNAME else (resolved / REFORGE_DIRNAME)
    modules_root = base_reforge / MODULES_DIRNAME
    if not modules_root.is_dir():
        return []

    discovered: list[tuple[str, Path]] = []
    for entry in sorted(modules_root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        if (
            (entry / "state.json").is_file()
            or (entry / "discovery").is_dir()
            or (entry / "reimagine").is_dir()
        ):
            discovered.append((entry.name, entry.resolve()))
    return discovered


def resolve_klm_budget_path(target: Path, module: str | None = None) -> Path:
    """Resolve o caminho de klm-budget.yaml a partir de um arquivo direto, repo, módulo ou .reforge/."""
    resolved = target.expanduser().resolve()
    if resolved.is_file() and module is None:
        return resolved
    return resolve_reforge_dir(resolved, module=module) / KLM_BUDGET_REL_PATH
