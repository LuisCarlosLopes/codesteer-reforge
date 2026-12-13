"""Testes de Source Adapters (DefaultAtlasAdapter, AdapterRegistry e scripts/adapter_runner.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from adapters.base import DetectionResult, LegacyScreenItem, NormalizedArtifacts, SourceAdapter
from adapters.default_atlas import DefaultAtlasAdapter
from adapters.registry import AdapterRegistry, create_default_registry
from scripts import adapter_runner
from tests.conftest import read_yaml_file, snapshot_directory_hashes


class SyntheticVb6Adapter:
    """Adaptador customizado sintético para provar extensibilidade P7 sem alterar o núcleo."""

    name: str = "synthetic_vb6"

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta arquivos .vbp/.frm no repositório alvo."""
        has_vbp = any(repo_path.rglob("*.vbp"))
        return DetectionResult(
            adapter_name=self.name,
            matched=has_vbp,
            confidence=0.95 if has_vbp else 0.0,
            detected_languages=["vb6"] if has_vbp else [],
            requires_staging=True,
            warnings=[],
        )

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Grava uma cópia normalizada apenas em staging_dir sem tocar no legado."""
        staging_dir.mkdir(parents=True, exist_ok=True)
        converted: dict[str, str] = {}
        for frm in sorted(repo_path.rglob("*.frm")):
            rel = frm.relative_to(repo_path)
            target = staging_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(frm.read_text(encoding="utf-8"), encoding="utf-8")
            converted[rel.as_posix()] = target.relative_to(staging_dir).as_posix()
        return NormalizedArtifacts(
            working_root=staging_dir,
            converted_files=converted,
            unreadable_binaries=["legacy_report.rpt"],
        )

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Retorna inventário determinístico sintético a partir de staging."""
        return [
            LegacyScreenItem(
                screen_id="SCR-001",
                title="frmOrderRelease",
                source_path="frmOrderRelease.frm",
                component_count=12,
                event_handlers=["cmdApprove_Click"],
                referenced_tables=["orders"],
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
    """Prova extensibilidade P7: registra adaptador customizado e seleciona maior confiança."""
    vb6_repo = tmp_path / "legacy-vb6"
    vb6_repo.mkdir()
    (vb6_repo / "OrderApp.vbp").write_text("Type=Exe\n", encoding="utf-8")
    (vb6_repo / "frmOrderRelease.frm").write_text("Begin VB.Form frmOrderRelease\nEnd\n", encoding="utf-8")

    registry: AdapterRegistry = create_default_registry()
    custom = SyntheticVb6Adapter()
    assert isinstance(custom, SourceAdapter)
    registry.register(custom)

    assert registry.list_adapters() == ["default_atlas", "synthetic_vb6"]
    best_adapter, detection = registry.detect_best(vb6_repo)
    assert best_adapter.name == "synthetic_vb6"
    assert detection.confidence == pytest.approx(0.95)
    assert detection.requires_staging is True

    # Repositório sem .vbp cai graciosamente no default_atlas.
    modern_repo = tmp_path / "modern-ts"
    modern_repo.mkdir()
    (modern_repo / "index.ts").write_text("export const x = 1;\n", encoding="utf-8")
    fallback_adapter, fallback_detection = registry.detect_best(modern_repo)
    assert fallback_adapter.name == "default_atlas"
    assert fallback_detection.confidence == pytest.approx(0.75)

    # Adaptador com requires_staging=True sem output_dir deve ser bloqueado (proteção P3).
    with pytest.raises(ValueError, match="exige staging"):
        adapter_runner.run_adapter(vb6_repo, output_dir=None, registry=registry)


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
    # Ignora apenas o .reforge criado no passo anterior.
    assert snapshot_directory_hashes(synthetic_legacy_repo, exclude={".reforge"}) == before_hashes
    assert before_strict != {}
