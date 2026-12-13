"""Testes do suporte multi-módulo (--module <slug>) para projetos grandes e monolitos."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codesteer_reforge.cli import app
from codesteer_reforge.paths import (
    list_reforge_modules,
    resolve_klm_budget_path,
    resolve_reforge_dir,
    validate_module_slug,
)
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, snapshot_directory_hashes

runner = CliRunner()


def _copy_example_artifacts_into(target_reforge_dir: Path, slice_slug: str = "001-order-release") -> None:
    """Copia os artefatos completos do exemplo de referência para um diretório de módulo."""
    for subdir in ("discovery", "reimagine", "prototype", "verification"):
        src = EXAMPLE_ORDER_RELEASE_DIR / subdir
        dst = target_reforge_dir / subdir
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

    handoff_dst = target_reforge_dir / "handoff"
    if handoff_dst.exists():
        shutil.rmtree(handoff_dst)
    handoff_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "handoff" / "constitution-patch.md",
        handoff_dst / "constitution-patch.md",
    )
    shutil.copytree(
        EXAMPLE_ORDER_RELEASE_DIR / "handoff" / "slices" / "001-order-release",
        handoff_dst / "slices" / slice_slug,
    )


def test_validate_module_slug_accepts_valid_and_rejects_unsafe_or_reserved() -> None:
    """Valida slug de módulo aceitando identificadores seguros e bloqueando traversal/reservados."""
    assert validate_module_slug("faturamento") == "faturamento"
    assert validate_module_slug("order-release") == "order-release"
    assert validate_module_slug("stock_v2") == "stock_v2"
    assert validate_module_slug("  billing-01  ") == "billing-01"

    invalid_slugs = [
        "",
        "   ",
        "../escape",
        "a/b",
        "Faturamento",
        "-leading-dash",
        "with space",
        "discovery",
        "reimagine",
        "modules",
        "skills",
        "agents",
    ]
    for bad in invalid_slugs:
        with pytest.raises(ValueError):
            validate_module_slug(bad)


def test_resolve_paths_and_list_modules(tmp_path: Path) -> None:
    """Resolve .reforge/modules/<slug>/ e lista módulos inicializados ordenadamente."""
    repo = tmp_path / "erp-monolith"
    repo.mkdir()

    billing_dir = resolve_reforge_dir(repo, module="billing")
    assert billing_dir == (repo / ".reforge" / "modules" / "billing").resolve()
    assert resolve_klm_budget_path(repo, module="billing") == (
        billing_dir / "reimagine" / "klm-budget.yaml"
    )

    # Também funciona quando o caminho passado já é o próprio .reforge/.
    assert resolve_reforge_dir(repo / ".reforge", module="billing") == billing_dir

    # Cria dois módulos e verifica listagem determinística.
    (repo / ".reforge" / "modules" / "stock" / "discovery").mkdir(parents=True)
    (repo / ".reforge" / "modules" / "billing" / "discovery").mkdir(parents=True)
    (repo / ".reforge" / "modules" / "empty-dir").mkdir(parents=True)

    listed = list_reforge_modules(repo)
    assert [slug for slug, _ in listed] == ["billing", "stock"]


def test_cli_rejects_invalid_module_slug(synthetic_legacy_repo: Path) -> None:
    """Garante erro amigável (exit 1) quando --module recebe slug inválido ou reservado."""
    res_traversal = runner.invoke(
        app,
        ["init", "--repo", str(synthetic_legacy_repo), "--module", "../escape"],
    )
    assert res_traversal.exit_code == 1
    assert "Slug de módulo inválido" in (res_traversal.stdout + res_traversal.stderr)

    res_reserved = runner.invoke(
        app,
        ["status", "--repo", str(synthetic_legacy_repo), "--module", "discovery"],
    )
    assert res_reserved.exit_code == 1
    assert "reservado" in (res_reserved.stdout + res_reserved.stderr)


def test_multi_module_parallel_lifecycle_and_collision_free_slice_export(
    synthetic_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Executa 2 módulos independentes no mesmo monolito e exporta ambos para o mesmo reforge-handoff/."""
    before_hashes = snapshot_directory_hashes(synthetic_legacy_repo, exclude={".reforge"})
    target_modern_repo = tmp_path / "modern-erp"
    target_modern_repo.mkdir()

    # 1. Inicializa dois módulos paralelos no mesmo monolito legado.
    init_fat = runner.invoke(
        app,
        [
            "init",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "faturamento",
            "--write-inventory",
            "--json",
        ],
    )
    assert init_fat.exit_code == 0, init_fat.output
    fat_payload = json.loads(init_fat.stdout)
    assert fat_payload["module"] == "faturamento"
    assert fat_payload["state"]["module"] == "faturamento"
    fat_dir = Path(fat_payload["reforge_dir"])
    assert fat_dir == (synthetic_legacy_repo / ".reforge" / "modules" / "faturamento").resolve()

    init_est = runner.invoke(
        app,
        [
            "init",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "estoque",
            "--write-inventory",
            "--json",
        ],
    )
    assert init_est.exit_code == 0, init_est.output
    est_payload = json.loads(init_est.stdout)
    assert est_payload["module"] == "estoque"
    est_dir = Path(est_payload["reforge_dir"])
    assert est_dir == (synthetic_legacy_repo / ".reforge" / "modules" / "estoque").resolve()

    # 2. `status` sem `--module` exibe automaticamente o painel consolidado dos 2 módulos.
    status_all_json = runner.invoke(
        app,
        ["status", "--repo", str(synthetic_legacy_repo), "--json"],
    )
    assert status_all_json.exit_code == 0, status_all_json.output
    summary = json.loads(status_all_json.stdout)
    assert summary["multi_module"] is True
    assert summary["module_count"] == 2
    assert [m["module"] for m in summary["modules"]] == ["estoque", "faturamento"]

    status_all_rich = runner.invoke(app, ["status", "--repo", str(synthetic_legacy_repo)])
    assert status_all_rich.exit_code == 0
    assert "faturamento" in status_all_rich.stdout
    assert "estoque" in status_all_rich.stdout

    # 3. Avança apenas `faturamento` até handoff e confirma que `estoque` permanece em `init`.
    _copy_example_artifacts_into(fat_dir, slice_slug="001-order-release")
    (fat_dir / "handoff" / "constitution-patch.md").write_text(
        "# Patch Faturamento\n- Invariante de alçada BR-001.\n",
        encoding="utf-8",
    )

    assert runner.invoke(
        app,
        ["advance", "discovery", "--repo", str(synthetic_legacy_repo), "--module", "faturamento"],
    ).exit_code == 0
    assert runner.invoke(
        app,
        ["check", str(synthetic_legacy_repo), "--module", "faturamento", "--phase", "discovery"],
    ).exit_code == 0
    assert runner.invoke(
        app,
        [
            "gate",
            "gate_1",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "faturamento",
            "--approved-by",
            "qa-lead",
        ],
    ).exit_code == 0
    assert runner.invoke(
        app,
        ["advance", "reimagine", "--repo", str(synthetic_legacy_repo), "--module", "faturamento"],
    ).exit_code == 0
    assert runner.invoke(
        app,
        [
            "klm",
            str(synthetic_legacy_repo),
            "--module",
            "faturamento",
            "--fail-on-regression",
            "--min-reduction",
            "30",
        ],
    ).exit_code == 0
    assert runner.invoke(
        app,
        ["advance", "verification", "--repo", str(synthetic_legacy_repo), "--module", "faturamento"],
    ).exit_code == 0
    assert runner.invoke(
        app,
        ["check", str(synthetic_legacy_repo), "--module", "faturamento", "--phase", "all"],
    ).exit_code == 0
    assert runner.invoke(
        app,
        [
            "gate",
            "gate_2",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "faturamento",
            "--approved-by",
            "qa-lead",
        ],
    ).exit_code == 0
    assert runner.invoke(
        app,
        ["advance", "handoff", "--repo", str(synthetic_legacy_repo), "--module", "faturamento"],
    ).exit_code == 0

    # Confirma isolamento: `estoque` continua intacto em `init`.
    est_status = json.loads(
        runner.invoke(
            app,
            ["status", "--repo", str(synthetic_legacy_repo), "--module", "estoque", "--json"],
        ).stdout
    )
    assert est_status["state"]["current_phase"] == "init"
    assert est_status["state"]["gates"]["gate_1"]["approved"] is False

    # 4. Prepara também `estoque` até handoff com fatia distinta e constituição própria.
    _copy_example_artifacts_into(est_dir, slice_slug="002-stock-allocation")
    (est_dir / "handoff" / "constitution-patch.md").write_text(
        "# Patch Estoque\n- Nunca permitir saldo negativo sem reserva.\n",
        encoding="utf-8",
    )
    for args in (
        ["advance", "discovery", "--repo", str(synthetic_legacy_repo), "--module", "estoque"],
        ["gate", "gate_1", "--repo", str(synthetic_legacy_repo), "--module", "estoque", "--approved-by", "ops"],
        ["advance", "reimagine", "--repo", str(synthetic_legacy_repo), "--module", "estoque"],
        ["advance", "verification", "--repo", str(synthetic_legacy_repo), "--module", "estoque"],
        ["gate", "gate_2", "--repo", str(synthetic_legacy_repo), "--module", "estoque", "--approved-by", "ops"],
        ["advance", "handoff", "--repo", str(synthetic_legacy_repo), "--module", "estoque"],
    ):
        res = runner.invoke(app, args)
        assert res.exit_code == 0, res.output

    # 5. Exporta ambos os módulos para o MESMO projeto alvo `reforge-handoff/` sem colisões.
    exp_fat = runner.invoke(
        app,
        [
            "export",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "faturamento",
            "--slice",
            "001-order-release",
            "--target",
            str(target_modern_repo),
            "--json",
        ],
    )
    assert exp_fat.exit_code == 0, exp_fat.output
    assert json.loads(exp_fat.stdout)["module"] == "faturamento"

    exp_est = runner.invoke(
        app,
        [
            "export",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "estoque",
            "--slice",
            "002-stock-allocation",
            "--target",
            str(target_modern_repo),
            "--json",
        ],
    )
    assert exp_est.exit_code == 0, exp_est.output
    assert json.loads(exp_est.stdout)["module"] == "estoque"

    # Reexportar `faturamento` deve ser 100% idempotente sem duplicar bloco em constitution.md.
    exp_fat_again = runner.invoke(
        app,
        [
            "export",
            "--repo",
            str(synthetic_legacy_repo),
            "--module",
            "faturamento",
            "--slice",
            "001-order-release",
            "--target",
            str(target_modern_repo),
        ],
    )
    assert exp_fat_again.exit_code == 0, exp_fat_again.output

    handoff_root = target_modern_repo / "reforge-handoff"
    constitution_text = (handoff_root / "constitution.md").read_text(encoding="utf-8")
    assert constitution_text.count("<!-- codesteer-reforge:faturamento:start -->") == 1
    assert constitution_text.count("<!-- codesteer-reforge:estoque:start -->") == 1
    assert "# Patch Faturamento" in constitution_text
    assert "# Patch Estoque" in constitution_text

    # ADRs de ambos os módulos coexistem sem sobrescrever um ao outro.
    adrs_dir = handoff_root / "adrs"
    assert (adrs_dir / "ADR-reforge-faturamento-intended-divergence-log.md").is_file()
    assert (adrs_dir / "ADR-reforge-estoque-intended-divergence-log.md").is_file()
    assert (adrs_dir / "ADR-reforge-faturamento-DIV-001.md").is_file()
    assert (adrs_dir / "ADR-reforge-estoque-DIV-001.md").is_file()

    # Dossiês de ambas as fatias existem intactos.
    assert (handoff_root / "slices" / "001-order-release" / "HANDOFF.md").is_file()
    assert (handoff_root / "slices" / "001-order-release" / "spec.md").is_file()
    assert (handoff_root / "slices" / "002-stock-allocation" / "HANDOFF.md").is_file()
    assert (handoff_root / "slices" / "002-stock-allocation" / "spec.md").is_file()

    # Prova matemática SHA-256 de imutabilidade absoluta sobre o monolito legado.
    after_hashes = snapshot_directory_hashes(synthetic_legacy_repo, exclude={".reforge"})
    assert after_hashes == before_hashes
