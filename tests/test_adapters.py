"""Testes de Source Adapters (DefaultAtlasAdapter, AdapterRegistry e scripts/adapter_runner.py)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from adapters.base import (
    DetectionResult,
    LegacyScreenItem,
    NormalizedArtifacts,
    SourceAdapter,
)
from adapters.default_atlas import DefaultAtlasAdapter
from adapters.registry import AdapterRegistry, create_default_registry
from scripts import adapter_runner
from tests.conftest import REPO_ROOT, read_yaml_file, snapshot_directory_hashes

# Expressão regular para detectar acoplamento indevido a stacks legadas no núcleo (violação de P7).
_FORBIDDEN_CORE_STACK_PATTERN: re.Pattern[str] = re.compile(
    r"(?:\bvb6\b|\bdelphi\b|\.(?:vbp|frm|dfm|dpr|fmx)\b)",
    re.IGNORECASE,
)


class SyntheticCobolAdapter:
    """Adaptador customizado sintético (4º adaptador) para provar extensibilidade P7."""

    name: str = "synthetic_cobol"

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta programas COBOL (.cbl) no repositório alvo com alta confiança."""
        has_cobol = any(repo_path.rglob("*.cbl"))
        return DetectionResult(
            adapter_name=self.name,
            matched=has_cobol,
            confidence=0.98 if has_cobol else 0.0,
            detected_languages=["cobol"] if has_cobol else [],
            requires_staging=True,
            warnings=[],
        )

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Grava uma cópia normalizada apenas em staging_dir sem tocar no legado."""
        staging_dir.mkdir(parents=True, exist_ok=True)
        converted: dict[str, str] = {}
        for cbl in sorted(repo_path.rglob("*.cbl")):
            rel = cbl.relative_to(repo_path)
            target = staging_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(cbl.read_text(encoding="utf-8"), encoding="utf-8")
            converted[rel.as_posix()] = target.relative_to(staging_dir).as_posix()
        return NormalizedArtifacts(
            working_root=staging_dir,
            converted_files=converted,
            unreadable_binaries=["PAYROLL.LOAD"],
        )

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Retorna inventário determinístico sintético de mapa BMS/CICS a partir de staging."""
        _ = working_root
        return [
            LegacyScreenItem(
                screen_id="SCR-001",
                title="BMS Order Release Map",
                source_path="ORDERREL.cbl",
                component_count=8,
                event_handlers=["PF3_RETURN", "ENTER_APPROVE"],
                referenced_tables=["ORDERS"],
            )
        ]


def test_default_atlas_detect_with_and_without_code_index(synthetic_legacy_repo: Path) -> None:
    """Valida detecção de linguagens modernas, confiança e aviso de fallback gracioso sem Atlas."""
    adapter = DefaultAtlasAdapter()
    assert isinstance(adapter, SourceAdapter)

    # Sem .code-index/ -> fallback gracioso com aviso explícito e confiança 0.75.
    res_no_index = adapter.detect(synthetic_legacy_repo)
    assert res_no_index.matched is True
    assert res_no_index.adapter_name == "default_atlas"
    assert res_no_index.confidence == pytest.approx(0.75)
    assert res_no_index.requires_staging is False
    assert "typescript" in res_no_index.detected_languages
    assert "sql" in res_no_index.detected_languages
    assert any(".code-index" in warning for warning in res_no_index.warnings)

    # Com .code-index/ -> confiança 0.90 e zero warnings de fallback.
    (synthetic_legacy_repo / ".code-index").mkdir()
    res_with_index = adapter.detect(synthetic_legacy_repo)
    assert res_with_index.matched is True
    assert res_with_index.confidence == pytest.approx(0.90)
    assert res_with_index.warnings == []


def test_default_atlas_preprocess_is_strictly_readonly_noop(
    synthetic_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Garante que DefaultAtlasAdapter.preprocess() não cria nem modifica nenhum arquivo."""
    before = snapshot_directory_hashes(synthetic_legacy_repo, exclude=set())
    staging_dir = tmp_path / "should-not-be-created"

    adapter = DefaultAtlasAdapter()
    artifacts = adapter.preprocess(synthetic_legacy_repo, staging_dir)

    assert artifacts.working_root == synthetic_legacy_repo.resolve()
    assert artifacts.converted_files == {}
    assert artifacts.unreadable_binaries == []
    assert not staging_dir.exists()
    assert snapshot_directory_hashes(synthetic_legacy_repo, exclude=set()) == before


def test_default_atlas_extract_ui_inventory_extracts_six_screens(
    synthetic_legacy_repo: Path,
) -> None:
    """Extrai 6 telas TSX (SCR-001..SCR-006), controles, handlers e referências SQL/REST."""
    adapter = DefaultAtlasAdapter()
    screens = adapter.extract_ui_inventory(synthetic_legacy_repo)

    assert len(screens) == 6
    assert [s.screen_id for s in screens] == [
        "SCR-001",
        "SCR-002",
        "SCR-003",
        "SCR-004",
        "SCR-005",
        "SCR-006",
    ]
    # Arquivo .test.tsx deve ser ignorado automaticamente.
    assert all(".test." not in s.source_path for s in screens)

    by_path = {s.source_path: s for s in screens}
    overdue = by_path["src/screens/OverdueInvoicesScreen.tsx"]
    assert overdue.title == "Titulos Vencidos do Cliente"
    assert overdue.component_count >= 2
    assert "onClick" in overdue.event_handlers
    assert "overdue_invoices" in overdue.referenced_tables
    assert "customers" in overdue.referenced_tables
    assert "/api/v1/finance/overdue" in overdue.referenced_tables

    approval_modal = by_path["src/screens/ReleaseApprovalModal.tsx"]
    assert approval_modal.title == "Liberacao Gerencial do Pedido"
    assert "orders" in approval_modal.referenced_tables
    assert "/api/v1/orders/approve" in approval_modal.referenced_tables
    assert "onChange" in approval_modal.event_handlers
    assert "onClick" in approval_modal.event_handlers


def test_adapter_registry_custom_adapter_extensibility_and_detect_best(tmp_path: Path) -> None:
    """Prova extensibilidade P7: registro padrão + 4º adaptador customizado selecionando maior confiança."""
    cobol_repo = tmp_path / "legacy-cobol"
    cobol_repo.mkdir()
    (cobol_repo / "ORDERREL.cbl").write_text(
        "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. ORDERREL.\n",
        encoding="utf-8",
    )

    registry: AdapterRegistry = create_default_registry()
    assert registry.list_adapters() == ["default_atlas", "vb6", "delphi"]

    custom = SyntheticCobolAdapter()
    assert isinstance(custom, SourceAdapter)
    registry.register(custom)

    assert registry.list_adapters() == ["default_atlas", "vb6", "delphi", "synthetic_cobol"]
    best_adapter, detection = registry.detect_best(cobol_repo)
    assert best_adapter.name == "synthetic_cobol"
    assert detection.confidence == pytest.approx(0.98)
    assert detection.detected_languages == ["cobol"]
    assert detection.requires_staging is True

    # Repositório TypeScript moderno cai graciosamente no default_atlas.
    modern_repo = tmp_path / "modern-ts"
    modern_repo.mkdir()
    (modern_repo / "index.ts").write_text("export const x = 1;\n", encoding="utf-8")
    fallback_adapter, fallback_detection = registry.detect_best(modern_repo)
    assert fallback_adapter.name == "default_atlas"
    assert fallback_detection.confidence == pytest.approx(0.75)

    # Adaptador com requires_staging=True sem output_dir deve ser bloqueado (proteção P3).
    with pytest.raises(ValueError, match="exige staging"):
        adapter_runner.run_adapter(cobol_repo, output_dir=None, registry=registry)


def test_p7_core_is_language_agnostic_no_vb6_or_delphi_coupling() -> None:
    """Guarda arquitetural P7: scripts/, codesteer_reforge/ e schemas/ não acoplam vb6 ou delphi."""
    protected_dirs = (
        REPO_ROOT / "scripts",
        REPO_ROOT / "codesteer_reforge",
        REPO_ROOT / "schemas",
    )
    inspected_files = 0
    violations: list[str] = []

    for base_dir in protected_dirs:
        assert base_dir.is_dir(), f"Diretório protegido ausente: {base_dir}"
        for path in sorted(base_dir.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() not in {".py", ".json", ".yaml", ".yml"}:
                continue
            inspected_files += 1
            rel_path = path.relative_to(REPO_ROOT).as_posix()
            for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                match = _FORBIDDEN_CORE_STACK_PATTERN.search(line)
                if match is not None:
                    violations.append(f"{rel_path}:{line_no} -> '{match.group(0)}' em: {line.strip()}")

    assert inspected_files > 0
    assert violations == [], (
        "Violação da Regra P7 (núcleo agnóstico de linguagem): encontradas referências "
        "acopladas a stacks legadas fora de adapters/:\n" + "\n".join(violations)
    )


def test_adapter_runner_preserves_legacy_repo_sha256_immutability(
    synthetic_legacy_repo: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Prova por SHA-256 que scripts/adapter_runner.py não altera nada no repositório legado."""
    before_hashes = snapshot_directory_hashes(synthetic_legacy_repo, exclude={".reforge"})
    out_dir = synthetic_legacy_repo / ".reforge"

    rc = adapter_runner.main(
        [
            "--repo",
            str(synthetic_legacy_repo),
            "--output",
            str(out_dir),
            "--write-inventory",
            "--json",
        ]
    )
    assert rc == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["adapter"] == "default_atlas"
    assert payload["inventory"]["screen_count"] == 6

    written_path = Path(payload["inventory_written_path"])
    assert written_path == (out_dir / "discovery" / "legacy-screens.yaml").resolve()
    assert written_path.is_file()

    saved_inventory = read_yaml_file(written_path)
    assert saved_inventory["version"] == 1
    assert saved_inventory["screen_count"] == 6
    assert len(saved_inventory["screens"]) == 6

    data_catalog_path = Path(payload["data_catalog_path"])
    surface_path = Path(payload["surface_path"])
    assert data_catalog_path == (out_dir / "discovery" / "data-catalog.yaml").resolve()
    assert surface_path == (out_dir / "discovery" / "surface.json").resolve()
    assert data_catalog_path.is_file()
    assert surface_path.is_file()

    saved_catalog = read_yaml_file(data_catalog_path)
    assert saved_catalog["version"] == 1
    assert saved_catalog["source_adapter"] == "default_atlas"
    assert all(not t["name"].startswith("/api/") for t in saved_catalog["tables"])

    saved_surface = json.loads(surface_path.read_text(encoding="utf-8"))
    assert saved_surface["counts"]["screens"] == 6
    assert saved_surface["counts"]["tables"] == len(saved_catalog["tables"])

    # Prova matemática de imutabilidade absoluta (P3): 0 bytes alterados fora de .reforge/.
    after_hashes = snapshot_directory_hashes(synthetic_legacy_repo, exclude={".reforge"})
    assert after_hashes == before_hashes

    # Testa também saída isolada fora do repositório legado (0 arquivos criados no repo).
    external_out = tmp_path / "external-reforge"
    before_strict = snapshot_directory_hashes(synthetic_legacy_repo, exclude=set())
    result = adapter_runner.run_adapter(
        repo_path=synthetic_legacy_repo,
        output_dir=external_out,
        write_inventory=True,
    )
    assert Path(result["inventory_written_path"]).is_relative_to(external_out.resolve())
    assert Path(result["data_catalog_path"]).is_relative_to(external_out.resolve())
    assert Path(result["surface_path"]).is_relative_to(external_out.resolve())
    # Ignora apenas o .reforge criado no passo anterior.
    assert snapshot_directory_hashes(synthetic_legacy_repo, exclude={".reforge"}) == before_hashes
    assert before_strict != {}
