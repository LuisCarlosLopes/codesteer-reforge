"""Resolução robusta de caminhos do pacote, schemas, artefatos canônicos e diretórios .reforge."""

from __future__ import annotations

import importlib.resources
from pathlib import Path

REFORGE_DIRNAME: str = ".reforge"
KLM_BUDGET_REL_PATH: Path = Path("reimagine") / "klm-budget.yaml"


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


def resolve_reforge_dir(target: Path) -> Path:
    """Resolve o diretório de artefatos Reforge a partir de um repositório ou pasta direta.

    Aceita tanto o caminho do repositório legado (retornando `<target>/.reforge`) quanto
    um diretório de artefatos standalone que já contenha `state.json`, `discovery/` ou
    `reimagine/` (como `examples/order-release-reforge/` ou `evals/cases/.../`).
    """
    resolved = target.expanduser().resolve()
    if resolved.name == REFORGE_DIRNAME:
        return resolved

    if (
        (resolved / "state.json").is_file()
        or (resolved / "discovery").is_dir()
        or (resolved / "reimagine").is_dir()
    ):
        return resolved

    return resolved / REFORGE_DIRNAME


def resolve_klm_budget_path(target: Path) -> Path:
    """Resolve o caminho de klm-budget.yaml a partir de um arquivo direto, repo ou .reforge/."""
    resolved = target.expanduser().resolve()
    if resolved.is_file():
        return resolved
    return resolve_reforge_dir(resolved) / KLM_BUDGET_REL_PATH
