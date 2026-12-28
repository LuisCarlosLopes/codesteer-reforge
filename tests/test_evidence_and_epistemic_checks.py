"""Testes de evidências autenticadas, paginação por orçamento (inspect) e guardas epistêmicas."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from codesteer_reforge.cli import app
from scripts import evidence as evidence_mod
from scripts.evidence import (
    compute_evidence_id,
    compute_file_sha256,
    import_evidence_to_bundle,
    inspect_reforge_view,
    verify_evidence_bundle,
)
from scripts.ledger_check import check_reforge_dir
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, read_yaml_file, write_yaml_file

runner = CliRunner()


def _clone_example(tmp_path: Path, name: str = "reforge-case") -> Path:
    """Copia o exemplo completo order-release-reforge para um diretório temporário isolado."""
    dest = tmp_path / name
    shutil.copytree(EXAMPLE_ORDER_RELEASE_DIR, dest)
    return dest


def test_import_local_and_external_evidence_json_authenticates_and_verifies(tmp_path: Path) -> None:
    """Valida importação de evidência local e JSON estruturado externo (envelope summary + delivery) com SHA-256."""
    reforge_dir = _clone_example(tmp_path)

    # 1. Evidência JSON estruturada externa (envelope summary + delivery).
    ext_json_path = tmp_path / "external-legacy-dll.json"
    ext_payload = {
        "summary": {
            "evidence_id": "ev_ext_998877665544",
            "tool": "analyze_function",
            "confidence": "observed",
            "analysis_profile": {"provider": "static_decompiler", "arch": "x86"},
            "normalized_result": {
                "target_path": "bin/credit_engine.dll",
                "parent_evidence_id": "ev_ext_parent_001122",
                "limitations": ["Apenas funcoes exportadas analisadas"],
            },
        },
        "delivery": {"budget_bytes": 32768, "truncated": True},
    }
    ext_json_path.write_text(json.dumps(ext_payload), encoding="utf-8")

    res_ext = import_evidence_to_bundle(
        reforge_dir,
        ext_json_path,
        rule_ids=["BR-001"],
    )
    assert res_ext["status"] == "added"
    rec = res_ext["record"]
    assert rec["provider"] == "external_inspector"
    assert rec["source_kind"] == "external_evidence"
    assert rec["authority"] == "observed"
    assert rec["upstream_evidence_id"] == "ev_ext_998877665544"
    assert rec["location"] == "bin/credit_engine.dll"
    assert rec["artifact_digest"] == compute_file_sha256(ext_json_path)
    assert rec["evidence_id"].startswith("ev_")
    assert rec["limitations"] == ["Apenas funcoes exportadas analisadas"]
    assert rec["rule_ids"] == ["BR-001"]

    # Reimportação idempotente mescla rule_ids sem duplicar o registro.
    res_ext_again = import_evidence_to_bundle(
        reforge_dir,
        ext_json_path,
        rule_ids=["BR-002"],
    )
    assert res_ext_again["status"] == "updated"
    assert res_ext_again["records_total"] == 1
    assert res_ext_again["record"]["rule_ids"] == ["BR-001", "BR-002"]

    # 2. Evidência local de código-fonte.
    src_file = tmp_path / "approval.ts"
    src_file.write_text("export function approve() { return true; }\n", encoding="utf-8")
    res_local = import_evidence_to_bundle(
        reforge_dir,
        src_file,
        source_kind="code",
        authority="observed",
        location="src/orders/approval.ts:48-73",
        summary="Validacao de alcada gerencial observada no codigo-fonte.",
        rule_ids=["BR-001"],
    )
    assert res_local["status"] == "added"
    assert res_local["records_total"] == 2

    # 3. Verificação criptográfica do bundle passa com 0 erros.
    verification = verify_evidence_bundle(reforge_dir)
    assert verification["exists"] is True
    assert verification["valid"] is True
    assert verification["records_count"] == 2
    assert verification["issues"] == []

    # 4. Adulteração do resumo de um registro é detectada deterministicamente.
    bundle_path = reforge_dir / "discovery" / "evidence-bundle.yaml"
    bundle_data = read_yaml_file(bundle_path)
    bundle_data["records"][0]["summary"] = "Resumo adulterado manualmente"
    write_yaml_file(bundle_path, bundle_data)

    tampered = verify_evidence_bundle(reforge_dir)
    assert tampered["valid"] is False
    assert any(issue["code"] == "INVALID_EVIDENCE_DIGEST" for issue in tampered["issues"])


def test_ledger_check_enforces_epistemic_authority_unknown_lifecycle_and_transitive_closure(
    tmp_path: Path,
) -> None:
    """Valida autoridade epistêmica, unknown_lifecycle, bundle autenticado e fecho transitivo seguro contra ciclos."""
    # Cenário A: Regra CONFIRMED com evidência externa autenticada (observed) e unknown resolvido -> PASS.
    valid_dir = _clone_example(tmp_path, "valid-epistemic")
    ext_file = tmp_path / "external-ok.json"
    ext_file.write_text(
        json.dumps(
            {
                "evidence_id": "ev_ext_valid_01",
                "tool": "inspect_artifact",
                "confidence": "observed",
                "normalized_result": {"target_path": "bin/tax_calc.dll"},
            }
        ),
        encoding="utf-8",
    )
    imported = import_evidence_to_bundle(valid_dir, ext_file, rule_ids=["BR-001"])
    ev_id = imported["record"]["evidence_id"]
    ev_digest = imported["record"]["artifact_digest"]

    ledger_path = valid_dir / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    ledger["rules"][0]["origin"]["source"] = "external_evidence"
    ledger["rules"][0]["origin"]["evidence_authority"] = "observed"
    ledger["rules"][0]["origin"]["evidence_id"] = ev_id
    ledger["rules"][0]["origin"]["artifact_digest"] = ev_digest
    ledger["rules"][0]["unknown_lifecycle"] = {
        "status": "resolved",
        "revision": 2,
        "resolved_by": "gate_1:analista",
        "resolution_evidence_id": ev_id,
    }
    # Ciclo benigno entre duas regras ativas e válidas não causa loop infinito.
    ledger["rules"][0]["depends_on"] = ["BR-002"]
    ledger["rules"][1]["depends_on"] = ["BR-001"]
    write_yaml_file(ledger_path, ledger)

    report_ok = check_reforge_dir(valid_dir, phase="all")
    assert report_ok.passed is True
    assert report_ok.summary["evidence_records_total"] == 1
    assert report_ok.summary["rules_with_dependencies"] == 2
    assert report_ok.summary["active_unknowns_total"] == 0

    # Cenário B: Promoção ilegal de inferred para CONFIRMED via bundle + regra PRESERVE dependente de RETIRE.
    invalid_dir = _clone_example(tmp_path, "invalid-epistemic")
    inferred_file = tmp_path / "external-inferred.json"
    inferred_file.write_text(
        json.dumps(
            {
                "evidence_id": "ev_ext_inf_02",
                "tool": "analyze_function",
                "confidence": "inferred",
                "normalized_result": {"target_path": "bin/unknown.dll"},
            }
        ),
        encoding="utf-8",
    )
    inf_imported = import_evidence_to_bundle(invalid_dir, inferred_file, rule_ids=["BR-001"])
    inf_ev_id = inf_imported["record"]["evidence_id"]

    inv_ledger_path = invalid_dir / "discovery" / "rule-ledger.yaml"
    inv_ledger = read_yaml_file(inv_ledger_path)
    inv_ledger["rules"][0]["origin"]["evidence_id"] = inf_ev_id
    # BR-001 (PRESERVE) depende de BR-003 (RETIRE) sem EVOLVE/DIV -> DEPENDENCY_RETIRED_CONFLICT.
    inv_ledger["rules"][0]["depends_on"] = ["BR-003"]
    # BR-002 com unknown_lifecycle aberto -> OPEN_UNKNOWN.
    inv_ledger["rules"][1]["unknown_lifecycle"] = {"status": "open", "revision": 1}
    write_yaml_file(inv_ledger_path, inv_ledger)

    report_fail = check_reforge_dir(invalid_dir, phase="all")
    assert report_fail.passed is False
    codes = {err.code for err in report_fail.errors}
    assert "INVALID_EVIDENCE_AUTHORITY" in codes
    assert "DEPENDENCY_RETIRED_CONFLICT" in codes
    assert "OPEN_UNKNOWN" in codes


def test_inspect_reforge_view_respects_delivery_budget_and_pagination(tmp_path: Path) -> None:
    """Valida paginação e corte determinístico por orçamento de entrega (--budget-bytes) em inspect."""
    reforge_dir = _clone_example(tmp_path, "budget-case")

    # Expande o ledger para 12 regras para testar truncamento sob orçamento enxuto.
    ledger_path = reforge_dir / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    base_rule = dict(ledger["rules"][0])
    for idx in range(10, 22):
        cloned = dict(base_rule)
        cloned["id"] = f"BR-{idx:03d}"
        cloned["title"] = f"Regra sintetica detalhada numero {idx} para teste de orcamento"
        cloned["statement"] = "Descricao extensa para validar corte deterministico por bytes UTF-8. " * 6
        ledger["rules"].append(cloned)
    write_yaml_file(ledger_path, ledger)

    # Orçamento de 1400 bytes deve truncar antes de entregar todas as 16 regras.
    page1 = inspect_reforge_view(reforge_dir, view="rules", offset=0, limit=20, budget_bytes=1400)
    delivery1 = page1["delivery"]
    assert delivery1["total_items"] == 16
    assert delivery1["truncated"] is True
    assert delivery1["has_more"] is True
    assert 1 <= delivery1["returned_items"] < 16
    assert delivery1["returned_bytes"] <= 1400
    assert delivery1["next_offset"] == delivery1["returned_items"]

    # Segunda página continua exatamente do next_offset sem duplicação.
    page2 = inspect_reforge_view(
        reforge_dir,
        view="rules",
        offset=delivery1["next_offset"],
        limit=20,
        budget_bytes=1400,
    )
    ids_p1 = {item["id"] for item in page1["items"]}
    ids_p2 = {item["id"] for item in page2["items"]}
    assert ids_p1.isdisjoint(ids_p2)

    # Filtro por domínio funciona corretamente.
    filtered = inspect_reforge_view(reforge_dir, view="rules", domain="pricing_margin")
    assert [item["id"] for item in filtered["items"]] == ["SH-001"]

    # Visão summary retorna contagens exatas.
    summary = inspect_reforge_view(reforge_dir, view="summary")
    assert summary["counts"]["rules_total"] == 16
    assert summary["counts"]["legacy_screens_total"] == 6
    assert summary["counts"]["parity_entries_total"] == 3


def test_cli_inspect_and_evidence_commands_end_to_end(tmp_path: Path) -> None:
    """Testa codesteer-reforge inspect, evidence import e evidence verify via CLI Typer (com --json)."""
    reforge_dir = _clone_example(tmp_path, "cli-ev")
    sample_doc = tmp_path / "calc.sql"
    sample_doc.write_text("CREATE PROCEDURE sp_tax AS SELECT 1;\n", encoding="utf-8")

    # evidence import via CLI
    res_imp = runner.invoke(
        app,
        [
            "evidence",
            "import",
            str(sample_doc),
            "--repo",
            str(reforge_dir),
            "--source-kind",
            "sql_static",
            "--authority",
            "observed",
            "--location",
            "db/sp_tax.sql:1",
            "--rule-id",
            "BR-002",
            "--json",
        ],
    )
    assert res_imp.exit_code == 0, res_imp.stdout
    imp_payload = json.loads(res_imp.stdout)
    assert imp_payload["status"] == "added"
    assert imp_payload["record"]["evidence_id"].startswith("ev_")

    # evidence verify via CLI
    res_ver = runner.invoke(app, ["evidence", "verify", str(reforge_dir), "--json"])
    assert res_ver.exit_code == 0, res_ver.stdout
    ver_payload = json.loads(res_ver.stdout)
    assert ver_payload["valid"] is True
    assert ver_payload["records_count"] == 1

    # inspect --view evidence via CLI
    res_insp = runner.invoke(
        app,
        ["inspect", str(reforge_dir), "--view", "evidence", "--json"],
    )
    assert res_insp.exit_code == 0, res_insp.stdout
    insp_payload = json.loads(res_insp.stdout)
    assert insp_payload["delivery"]["total_items"] == 1
    assert insp_payload["items"][0]["evidence_id"] == imp_payload["record"]["evidence_id"]

    # Execução standalone de scripts/evidence.py
    rc = evidence_mod.main(["verify", str(reforge_dir)])
    assert rc == 0


def test_compute_evidence_id_is_deterministic() -> None:
    """Garante determinismo puro na geração do evidence_id."""
    digest = "sha256:" + "a" * 64
    ev1 = compute_evidence_id(
        source_kind="code",
        location="src/a.py:10",
        artifact_digest=digest,
        authority="observed",
        summary="Fato confirmado",
    )
    ev2 = compute_evidence_id(
        source_kind="code",
        location="src/a.py:10",
        artifact_digest=digest,
        authority="observed",
        summary="Fato confirmado",
    )
    assert ev1 == ev2
    assert ev1.startswith("ev_") and len(ev1) == 19


def test_inspect_data_view_and_budget_pagination(tmp_path: Path) -> None:
    """Valida inspect --view data (tables, views, programmables), contagem em summary e corte por budget_bytes."""
    reforge_dir = _clone_example(tmp_path, "data-view-case")

    # Adiciona uma view e tabelas sintéticas extras ao data-catalog.yaml para exercitar paginação.
    catalog_path = reforge_dir / "discovery" / "data-catalog.yaml"
    catalog = read_yaml_file(catalog_path)
    catalog["views"] = [
        {
            "name": "vw_pedidos_pendentes",
            "origin": {"source": "sql_ddl", "location": "db/views/vw_pedidos_pendentes.sql:1"},
            "confidence": "CONFIRMED",
            "referenced_tables": ["ped_cab", "cli_cad"],
        }
    ]
    base_table = dict(catalog["tables"][0])
    for idx in range(1, 10):
        extra = dict(base_table)
        extra["name"] = f"tbl_historico_auditoria_{idx:02d}"
        extra["origin"] = {
            "source": "sql_ddl",
            "location": f"db/schema/010_audit_{idx:02d}.sql:10",
        }
        catalog["tables"].append(extra)
    write_yaml_file(catalog_path, catalog)

    # Summary deve refletir data_tables_total exato (5 originais + 9 extras = 14) e listar 'data'.
    summary = inspect_reforge_view(reforge_dir, view="summary")
    assert summary["counts"]["data_tables_total"] == 14
    assert "data" in summary["available_views"]

    # Visão completa sem truncamento combina tables, views e programmables.
    full = inspect_reforge_view(reforge_dir, view="data", offset=0, limit=50)
    assert full["view"] == "data"
    assert full["catalog_exists"] is True
    assert full["delivery"]["total_items"] == 16  # 14 tables + 1 view + 1 function
    kinds = {item["kind"] for item in full["items"]}
    assert {"table", "view", "function"} <= kinds
    first_table = next(item for item in full["items"] if item["name"] == "usr_acesso")
    assert first_table["kind"] == "table"
    assert first_table["column_count"] == 5
    assert first_table["confidence"] == "CONFIRMED"
    assert first_table["origin"]["source"] == "sql_ddl"

    # Respeita teto restrito de budget_bytes e pagina sem duplicação.
    page1 = inspect_reforge_view(reforge_dir, view="data", offset=0, limit=50, budget_bytes=1200)
    d1 = page1["delivery"]
    assert d1["total_items"] == 16
    assert d1["truncated"] is True
    assert d1["has_more"] is True
    assert 1 <= d1["returned_items"] < 16
    assert d1["returned_bytes"] <= 1200
    assert d1["next_offset"] == d1["returned_items"]

    page2 = inspect_reforge_view(
        reforge_dir,
        view="data",
        offset=d1["next_offset"],
        limit=50,
        budget_bytes=1200,
    )
    names_p1 = {item["name"] for item in page1["items"]}
    names_p2 = {item["name"] for item in page2["items"]}
    assert names_p1.isdisjoint(names_p2)

    # CLI Typer --view data funciona end-to-end.
    cli_res = runner.invoke(app, ["inspect", str(reforge_dir), "--view", "data", "--json"])
    assert cli_res.exit_code == 0, cli_res.stdout
    cli_payload = json.loads(cli_res.stdout)
    assert cli_payload["view"] == "data"
    assert cli_payload["delivery"]["total_items"] == 16
