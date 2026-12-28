"""Testes de regressão do DelphiAdapter (Marco M4.3) com DFM binário TPF0, cp1252 e prova SHA-256."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from typer.testing import CliRunner

from adapters.base import SourceAdapter
from adapters.delphi.adapter import DelphiAdapter
from adapters.delphi.dfm_parser import (
    DfmBinary,
    DfmCollection,
    DfmCollectionItem,
    DfmIdent,
    DfmObject,
    DfmSet,
    DfmTypedValue,
    DfmValueType,
    binary_dfm_to_text,
    encode_dfm_object_to_binary,
    is_binary_dfm,
    parse_text_dfm,
)
from adapters.delphi.pas_linker import link_dfm_and_pas, parse_pas_unit
from adapters.registry import create_default_registry
from codesteer_reforge.cli import app
from tests.conftest import SCHEMAS_DIR, read_yaml_file, snapshot_directory_hashes

cli_runner = CliRunner()


def _load_rule_ledger_validator() -> Draft202012Validator:
    """Carrega o validador JSON Schema Draft 2020-12 oficial de schemas/rule-ledger.schema.json."""
    schema = json.loads((SCHEMAS_DIR / "rule-ledger.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _write_cp1252_crlf(path: Path, text: str) -> None:
    """Grava arquivo fonte Delphi em cp1252 real com quebras de linha CRLF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    crlf_text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    path.write_bytes(crlf_text.encode("cp1252"))


def _build_liberacao_dfm_tree() -> DfmObject:
    """Constrói uma árvore DfmObject realista de TfrmLiberacao para codificação binária TPF0."""
    btn_aprovar = DfmObject(
        name="btnAprovar",
        class_name="TButton",
        properties={
            "Left": 512,
            "Top": 340,
            "Caption": "Aprovar Liberação",
            "OnClick": DfmIdent("btnAprovarClick"),
        },
    )
    edt_desconto = DfmObject(
        name="edtDesconto",
        class_name="TEdit",
        properties={
            "Left": 120,
            "Top": 48,
            "Text": "0,00",
            "OnExit": DfmIdent("edtDescontoExit"),
        },
    )
    dbg_itens = DfmObject(
        name="dbgItens",
        class_name="TDBGrid",
        properties={
            "Left": 16,
            "Top": 96,
            "Columns": DfmCollection(
                items=[
                    DfmCollectionItem(
                        index=0,
                        properties={
                            "FieldName": "pedido_id",
                            "Title.Caption": "Código",
                            "Width": 80,
                        },
                    ),
                    DfmCollectionItem(
                        index=1,
                        properties={
                            "FieldName": "valor_total",
                            "Title.Caption": "Valor Total",
                            "Width": 120,
                        },
                    ),
                ]
            ),
        },
    )
    qry_pedidos = DfmObject(
        name="qryPedidos",
        class_name="TFDQuery",
        properties={
            "BeforePost": DfmIdent("qryPedidosBeforePost"),
            "SQL.Strings": [
                "SELECT p.id, p.valor_total",
                "FROM pedidos p",
                "WHERE p.status = 'PENDENTE'",
            ],
        },
    )

    return DfmObject(
        name="frmLiberacao",
        class_name="TfrmLiberacao",
        properties={
            "Left": 100,
            "Top": 80,
            "Caption": "Liberação de Pedidos",
            "Font.Style": DfmSet(["fsBold", "fsItalic"]),
            "TaxaAprovacao": DfmTypedValue(DfmValueType.VA_EXTENDED, 12.75),
            "LimiteGerencial": DfmTypedValue(DfmValueType.VA_CURRENCY, Decimal("1250.75")),
            "ObservacaoUtf8": DfmTypedValue(
                DfmValueType.VA_UTF8STRING,
                "Liberação automática — € ✓",
            ),
            "Icon.Data": DfmBinary(b"\xde\xad\xbe\xef\x01\x02\x03\x04"),
        },
        children=[btn_aprovar, edt_desconto, dbg_itens, qry_pedidos],
    )


@pytest.fixture()
def delphi_legacy_repo(tmp_path: Path) -> Path:
    """Cria um repositório legado Delphi realista com .dfm binário TPF0, .dfm texto, cp1252 e binários."""
    repo = tmp_path / "erp-pedidos-delphi"
    repo.mkdir()

    # Projeto .dpr em cp1252 real.
    dpr_content = (
        "program ErpPedidos;\n"
        "\n"
        "{ Aplicação principal de liberação de pedidos e análise de crédito }\n"
        "uses\n"
        "  Vcl.Forms,\n"
        "  uFrmLiberacao in 'forms\\uFrmLiberacao.pas' {frmLiberacao},\n"
        "  uFrmConsulta in 'forms\\uFrmConsulta.pas' {frmConsulta};\n"
        "\n"
        "begin\n"
        "  Application.Initialize;\n"
        "  Application.Title := 'ERP Pedidos — Liberação';\n"
        "  Application.Run;\n"
        "end.\n"
    )
    _write_cp1252_crlf(repo / "ErpPedidos.dpr", dpr_content)

    # 1. forms/uFrmLiberacao.dfm em formato BINÁRIO real TPF0.
    forms_dir = repo / "forms"
    forms_dir.mkdir(parents=True, exist_ok=True)
    binary_dfm = encode_dfm_object_to_binary(_build_liberacao_dfm_tree())
    (forms_dir / "uFrmLiberacao.dfm").write_bytes(binary_dfm)

    # 2. forms/uFrmLiberacao.pas em cp1252 real vinculado ao TfrmLiberacao.
    pas_liberacao = (
        "unit uFrmLiberacao;\n"
        "\n"
        "interface\n"
        "\n"
        "uses\n"
        "  System.SysUtils, Vcl.Forms, Vcl.StdCtrls, Vcl.DBGrids, FireDAC.Comp.Client;\n"
        "\n"
        "type\n"
        "  TfrmLiberacao = class(TForm)\n"
        "    btnAprovar: TButton;\n"
        "    edtDesconto: TEdit;\n"
        "    dbgItens: TDBGrid;\n"
        "    qryPedidos: TFDQuery;\n"
        "    procedure btnAprovarClick(Sender: TObject);\n"
        "    procedure edtDescontoExit(Sender: TObject);\n"
        "    procedure qryPedidosBeforePost(DataSet: TDataSet);\n"
        "  private\n"
        "    { Validação gerencial de crédito e títulos em atraso }\n"
        "  end;\n"
        "\n"
        "implementation\n"
        "\n"
        "{$R *.dfm}\n"
        "\n"
        "procedure TfrmLiberacao.btnAprovarClick(Sender: TObject);\n"
        "var\n"
        "  sSql: string;\n"
        "begin\n"
        "  { Comentário com FROM tabela_comentada_ignorada não deve ser extraído }\n"
        "  sSql := 'SELECT c.id, c.limite_credito FROM clientes c WHERE c.ativo = 1';\n"
        "  qryPedidos.SQL.Add('SELECT t.id');\n"
        "  qryPedidos.SQL.Add('FROM titulos_vencidos t WHERE t.dias_atraso > 15');\n"
        "end;\n"
        "\n"
        "procedure TfrmLiberacao.edtDescontoExit(Sender: TObject);\n"
        "begin\n"
        "  // Recálculo do percentual de desconto concedido\n"
        "end;\n"
        "\n"
        "procedure TfrmLiberacao.qryPedidosBeforePost(DataSet: TDataSet);\n"
        "begin\n"
        "  // Checagem de invariante antes da gravação do pedido\n"
        "end;\n"
        "\n"
        "end.\n"
    )
    _write_cp1252_crlf(forms_dir / "uFrmLiberacao.pas", pas_liberacao)

    # 3. forms/uFrmConsulta.dfm em formato TEXTO com escape Delphi '#237' (í) e acentuação cp1252.
    dfm_consulta_text = (
        "object frmConsulta: TfrmConsulta\n"
        "  Left = 0\n"
        "  Top = 0\n"
        "  Caption = 'Consulta de T'#237'tulos'\n"
        "  object btnFiltrar: TButton\n"
        "    Left = 16\n"
        "    Top = 16\n"
        "    Caption = 'Filtrar Situação'\n"
        "    OnClick = btnFiltrarClick\n"
        "  end\n"
        "  object qryTitulos: TFDQuery\n"
        "    SQL.Strings = (\n"
        "      'SELECT id, vencimento'\n"
        "      'FROM titulos_receber'\n"
        "      'WHERE baixado = 0')\n"
        "  end\n"
        "end\n"
    )
    _write_cp1252_crlf(forms_dir / "uFrmConsulta.dfm", dfm_consulta_text)

    pas_consulta = (
        "unit uFrmConsulta;\n"
        "\n"
        "interface\n"
        "\n"
        "uses\n"
        "  Vcl.Forms, Vcl.StdCtrls, FireDAC.Comp.Client;\n"
        "\n"
        "type\n"
        "  TfrmConsulta = class(TForm)\n"
        "    btnFiltrar: TButton;\n"
        "    qryTitulos: TFDQuery;\n"
        "    procedure btnFiltrarClick(Sender: TObject);\n"
        "  end;\n"
        "\n"
        "implementation\n"
        "\n"
        "{$R *.dfm}\n"
        "\n"
        "procedure TfrmConsulta.btnFiltrarClick(Sender: TObject);\n"
        "begin\n"
        "  // Filtro de títulos em aberto para conferência\n"
        "end;\n"
        "\n"
        "end.\n"
    )
    _write_cp1252_crlf(forms_dir / "uFrmConsulta.pas", pas_consulta)

    # 4. forms/uFrmBroken.dfm corrompido/truncado com header TPF0\xFF\xFF (deve virar GAP sem quebrar).
    (forms_dir / "uFrmBroken.dfm").write_bytes(b"TPF0\xff\xff")

    # 5. Binários compilados sem código-fonte (.bpl e .dcu).
    lib_dir = repo / "lib"
    lib_dir.mkdir(parents=True, exist_ok=True)
    (lib_dir / "LegacyRules.bpl").write_bytes(b"MZ\x90\x00BPLBINARY")

    dcu_dir = repo / "dcu"
    dcu_dir.mkdir(parents=True, exist_ok=True)
    (dcu_dir / "uFiscalClosed.dcu").write_bytes(b"\x00\x01\x02\x03DCUBINARY")

    return repo


def test_binary_dfm_detection_and_roundtrip_all_value_types_and_filer_flags() -> None:
    """Valida is_binary_dfm() e round-trip completo TPF0 -> texto -> AST cobrindo tipos e filer flags."""
    assert is_binary_dfm(b"TPF0\x00") is True
    assert is_binary_dfm(b"object frmMain: TfrmMain\nend\n") is False
    assert is_binary_dfm(b"") is False

    # Stream truncado/corrompido deve levantar ValueError de forma determinística.
    with pytest.raises(ValueError):
        binary_dfm_to_text(b"TPF0\xff\xff")

    # Árvore completa incluindo todos os TValueTypes críticos e filer flags inherited/inline/child_pos.
    inherited_child = DfmObject(
        name="pnlBase",
        class_name="TPanel",
        kind="inherited",
        child_pos=2,
        properties={
            "Enabled": True,
            "Visible": False,
            "OnClick": DfmIdent("pnlBaseClick"),
        },
    )
    inline_child = DfmObject(
        name="fraResumo",
        class_name="TfraResumoCredito",
        kind="inline",
        child_pos=5,
        properties={
            "Caption": "Resumo de Crédito",
            "BeforePost": DfmIdent("fraResumoBeforePost"),
        },
    )
    root = _build_liberacao_dfm_tree()
    root.children.extend([inherited_child, inline_child])

    raw_binary = encode_dfm_object_to_binary(root)
    assert is_binary_dfm(raw_binary) is True

    rendered_text = binary_dfm_to_text(raw_binary)
    assert "object frmLiberacao: TfrmLiberacao" in rendered_text
    assert "inherited pnlBase: TPanel [2]" in rendered_text
    assert "inline fraResumo: TfraResumoCredito [5]" in rendered_text

    parsed = parse_text_dfm(rendered_text)
    assert parsed is not None
    assert parsed.name == "frmLiberacao"
    assert parsed.class_name == "TfrmLiberacao"
    assert parsed.kind == "object"
    assert parsed.caption == "Liberação de Pedidos"

    # Validação de vaSet, vaExtended, vaCurrency, vaUTF8String e vaBinary após round-trip.
    assert parsed.properties["Font.Style"] == DfmSet(["fsBold", "fsItalic"])
    assert parsed.properties["TaxaAprovacao"] == pytest.approx(12.75)
    assert parsed.properties["LimiteGerencial"] == pytest.approx(1250.75)
    assert parsed.properties["ObservacaoUtf8"] == "Liberação automática — € ✓"
    assert parsed.properties["Icon.Data"] == DfmBinary(b"\xde\xad\xbe\xef\x01\x02\x03\x04")

    children_by_name = {child.name: child for child in parsed.children}

    # OnClick e BeforePost preservados como DfmIdent.
    assert children_by_name["btnAprovar"].properties["OnClick"] == DfmIdent("btnAprovarClick")
    assert children_by_name["qryPedidos"].properties["BeforePost"] == DfmIdent(
        "qryPedidosBeforePost"
    )

    # vaCollection com índices e propriedades preservados.
    columns = children_by_name["dbgItens"].properties["Columns"]
    assert isinstance(columns, DfmCollection)
    assert len(columns.items) == 2
    assert columns.items[0].index == 0
    assert columns.items[0].properties["FieldName"] == "pedido_id"
    assert columns.items[0].properties["Title.Caption"] == "Código"
    assert columns.items[1].index == 1
    assert columns.items[1].properties["FieldName"] == "valor_total"

    # Filer flags inherited, inline e child_pos preservados no round-trip completo.
    parsed_inherited = children_by_name["pnlBase"]
    assert parsed_inherited.kind == "inherited"
    assert parsed_inherited.child_pos == 2
    assert parsed_inherited.properties["Enabled"] is True
    assert parsed_inherited.properties["Visible"] is False
    assert parsed_inherited.properties["OnClick"] == DfmIdent("pnlBaseClick")

    parsed_inline = children_by_name["fraResumo"]
    assert parsed_inline.kind == "inline"
    assert parsed_inline.child_pos == 5
    assert parsed_inline.caption == "Resumo de Crédito"
    assert parsed_inline.properties["BeforePost"] == DfmIdent("fraResumoBeforePost")


def test_delphi_adapter_auto_detection_via_default_registry(
    delphi_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Detecta automaticamente projeto Delphi via create_default_registry() com confiança >= 0.95."""
    registry = create_default_registry()
    best_adapter, detection = registry.detect_best(delphi_legacy_repo)

    assert isinstance(best_adapter, SourceAdapter)
    assert isinstance(best_adapter, DelphiAdapter)
    assert best_adapter.name == "delphi"
    assert detection.matched is True
    assert detection.confidence >= 0.95
    assert detection.requires_staging is True
    assert "delphi" in detection.detected_languages
    assert any("tpf0" in warning.lower() for warning in detection.warnings)
    assert any("gap" in warning.lower() for warning in detection.warnings)
    assert any("cp1252" in warning.lower() for warning in detection.warnings)

    # Diretório inexistente ou vazio não deve dar match no DelphiAdapter.
    delphi_adapter = DelphiAdapter()
    assert delphi_adapter.detect(tmp_path / "nonexistent").matched is False
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert delphi_adapter.detect(empty_dir).matched is False


def test_delphi_preprocess_converts_tpf0_normalizes_cp1252_lines_and_records_unreadable_binaries(
    delphi_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Converte TPF0 -> texto UTF-8, normaliza cp1252 preservando linhas e isola corrompidos/binários."""
    cp1252_text_files = [
        "ErpPedidos.dpr",
        "forms/uFrmLiberacao.pas",
        "forms/uFrmConsulta.dfm",
        "forms/uFrmConsulta.pas",
    ]
    orig_line_counts: dict[str, int] = {}
    for rel in cp1252_text_files:
        raw = (delphi_legacy_repo / rel).read_bytes()
        with pytest.raises(UnicodeDecodeError):
            raw.decode("utf-8")
        orig_line_counts[rel] = len(raw.decode("cp1252").splitlines())

    assert is_binary_dfm((delphi_legacy_repo / "forms" / "uFrmLiberacao.dfm").read_bytes()) is True

    adapter = DelphiAdapter()
    staging_dir = tmp_path / "delphi-staging"

    # Proteção P3: staging_dir nunca pode coincidir com o repositório legado.
    with pytest.raises(ValueError, match="staging_dir"):
        adapter.preprocess(delphi_legacy_repo, delphi_legacy_repo)

    artifacts = adapter.preprocess(delphi_legacy_repo, staging_dir)
    assert artifacts.working_root == staging_dir.resolve()

    # 1. uFrmLiberacao.dfm binário TPF0 foi convertido para texto UTF-8 canônico em staging.
    staged_binary_dfm = Path(artifacts.converted_files["forms/uFrmLiberacao.dfm"])
    assert staged_binary_dfm.is_file()
    assert is_binary_dfm(staged_binary_dfm.read_bytes()) is False
    staged_dfm_text = staged_binary_dfm.read_text(encoding="utf-8")
    assert "object frmLiberacao: TfrmLiberacao" in staged_dfm_text
    assert "Caption = 'Liberação de Pedidos'" in staged_dfm_text

    # 2. Arquivos texto .dpr/.pas/.dfm foram normalizados cp1252 -> UTF-8 preservando contagem exata de linhas.
    for rel in cp1252_text_files:
        staged_file = Path(artifacts.converted_files[rel])
        assert staged_file.is_file()
        assert staged_file.is_relative_to(staging_dir.resolve())
        staged_text = staged_file.read_text(encoding="utf-8")
        assert len(staged_text.splitlines()) == orig_line_counts[rel], (
            f"Contagem de linhas divergiu em {rel}: "
            f"orig={orig_line_counts[rel]}, staged={len(staged_text.splitlines())}"
        )

    # 3. uFrmBroken.dfm corrompido + .bpl + .dcu caíram com segurança em unreadable_binaries.
    assert "forms/uFrmBroken.dfm" not in artifacts.converted_files
    assert not (staging_dir / "forms" / "uFrmBroken.dfm").exists()
    assert set(artifacts.unreadable_binaries) == {
        "dcu/uFiscalClosed.dcu",
        "forms/uFrmBroken.dfm",
        "lib/LegacyRules.bpl",
    }


def test_delphi_extract_ui_inventory_links_dfm_and_pas_events_and_merged_sql(
    delphi_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Vincula .dfm <-> .pas gerando SCR-001/SCR-002 com títulos UTF-8, handlers e SQL mesclados."""
    adapter = DelphiAdapter()
    artifacts = adapter.preprocess(delphi_legacy_repo, tmp_path / "staging")
    screens = adapter.extract_ui_inventory(artifacts.working_root)

    # uFrmBroken.dfm foi isolado como GAP; apenas os 2 forms válidos entram no inventário.
    assert len(screens) == 2
    assert [screen.screen_id for screen in screens] == ["SCR-001", "SCR-002"]

    by_path = {screen.source_path: screen for screen in screens}

    # SCR-001: forms/uFrmConsulta.dfm (texto com escape '#237' decodificado para 'í').
    consulta = by_path["forms/uFrmConsulta.dfm"]
    assert consulta.screen_id == "SCR-001"
    assert consulta.title == "Consulta de Títulos"
    assert consulta.component_count == 2  # btnFiltrar, qryTitulos
    assert consulta.event_handlers == ["btnFiltrar.OnClick -> btnFiltrarClick"]
    assert consulta.referenced_tables == ["titulos_receber"]

    # SCR-002: forms/uFrmLiberacao.dfm (convertido de TPF0 + vinculado ao uFrmLiberacao.pas).
    liberacao = by_path["forms/uFrmLiberacao.dfm"]
    assert liberacao.screen_id == "SCR-002"
    assert liberacao.title == "Liberação de Pedidos"
    assert liberacao.component_count == 4  # btnAprovar, edtDesconto, dbgItens, qryPedidos
    assert liberacao.event_handlers == [
        "btnAprovar.OnClick -> btnAprovarClick",
        "edtDesconto.OnExit -> edtDescontoExit",
        "qryPedidos.BeforePost -> qryPedidosBeforePost",
    ]
    # Tabelas mescladas do .dfm ('pedidos') + .pas ('clientes', 'titulos_vencidos').
    assert liberacao.referenced_tables == ["clientes", "pedidos", "titulos_vencidos"]
    assert "tabela_comentada_ignorada" not in liberacao.referenced_tables

    # Verifica resolução explícita dos handlers no pas_linker.
    staged_dfm = parse_text_dfm(
        (artifacts.working_root / "forms" / "uFrmLiberacao.dfm").read_text(encoding="utf-8")
    )
    assert staged_dfm is not None
    pas_info = parse_pas_unit(
        (artifacts.working_root / "forms" / "uFrmLiberacao.pas").read_text(encoding="utf-8")
    )
    linked = link_dfm_and_pas(staged_dfm, pas_info)
    assert linked["unit_name"] == "uFrmLiberacao"
    assert linked["unresolved_handlers"] == []
    assert len(linked["linked_handlers"]) == 3
    assert all(item["resolved_in_pas"] is True for item in linked["linked_handlers"])


def test_delphi_cli_init_and_adapt_write_valid_gaps_schema_and_prove_sha256_immutability(
    delphi_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Valida CLI init/adapt em repo Delphi, schema Draft 2020-12 dos GAPs e imutabilidade SHA-256."""
    before_hashes = snapshot_directory_hashes(delphi_legacy_repo, exclude={".reforge"})
    # ErpPedidos.dpr + 2 forms (.dfm+.pas) + uFrmBroken.dfm + .bpl + .dcu = 8 arquivos originais.
    assert len(before_hashes) == 8

    # 1. codesteer-reforge init --repo <delphi_repo> --write-inventory --json
    init_res = cli_runner.invoke(
        app,
        ["init", "--repo", str(delphi_legacy_repo), "--write-inventory", "--json"],
    )
    assert init_res.exit_code == 0, init_res.output
    init_payload: dict[str, Any] = json.loads(init_res.stdout)

    assert init_payload["state"]["adapter"] == "delphi"
    assert init_payload["adapter_detection"]["adapter_name"] == "delphi"
    assert init_payload["adapter_detection"]["confidence"] >= 0.95
    assert init_payload["adapter_detection"]["requires_staging"] is True
    assert init_payload["screen_count"] == 2

    reforge_dir = (delphi_legacy_repo / ".reforge").resolve()
    inventory_path = Path(init_payload["inventory_written_path"])
    gaps_path = Path(init_payload["gap_alerts_written_path"])
    assert inventory_path == reforge_dir / "discovery" / "legacy-screens.yaml"
    assert gaps_path == reforge_dir / "discovery" / "unreadable-binaries-gaps.yaml"
    assert inventory_path.is_file()
    assert gaps_path.is_file()

    saved_inventory = read_yaml_file(inventory_path)
    assert saved_inventory["version"] == 1
    assert saved_inventory["adapter"] == "delphi"
    assert saved_inventory["screen_count"] == 2
    assert {s["title"] for s in saved_inventory["screens"]} == {
        "Consulta de Títulos",
        "Liberação de Pedidos",
    }
    assert set(saved_inventory["unreadable_binaries"]) == {
        "dcu/uFiscalClosed.dcu",
        "forms/uFrmBroken.dfm",
        "lib/LegacyRules.bpl",
    }

    # Valida discovery/unreadable-binaries-gaps.yaml 100% contra schemas/rule-ledger.schema.json.
    gaps_doc = read_yaml_file(gaps_path)
    validator = _load_rule_ledger_validator()
    schema_errors = list(validator.iter_errors(gaps_doc))
    assert schema_errors == [], f"Violações de rule-ledger.schema.json: {schema_errors}"
    assert len(gaps_doc["rules"]) == 3
    assert all(rule["confidence"] == "GAP" for rule in gaps_doc["rules"])
    assert {rule["origin"]["location"] for rule in gaps_doc["rules"]} == {
        "dcu/uFiscalClosed.dcu:binary",
        "forms/uFrmBroken.dfm:binary",
        "lib/LegacyRules.bpl:binary",
    }

    # 2. codesteer-reforge adapt --repo <delphi_repo> --write-inventory --json em saída externa.
    external_out = tmp_path / "external-delphi-reforge"
    adapt_res = cli_runner.invoke(
        app,
        [
            "adapt",
            "--repo",
            str(delphi_legacy_repo),
            "--output",
            str(external_out),
            "--write-inventory",
            "--json",
        ],
    )
    assert adapt_res.exit_code == 0, adapt_res.output
    adapt_payload: dict[str, Any] = json.loads(adapt_res.stdout)
    assert adapt_payload["adapter"] == "delphi"
    assert adapt_payload["inventory"]["screen_count"] == 2
    assert Path(adapt_payload["inventory_written_path"]).is_relative_to(external_out.resolve())
    assert Path(adapt_payload["data_catalog_path"]).is_relative_to(external_out.resolve())
    assert Path(adapt_payload["surface_path"]).is_relative_to(external_out.resolve())
    saved_delphi_catalog = read_yaml_file(Path(adapt_payload["data_catalog_path"]))
    assert saved_delphi_catalog["source_adapter"] == "delphi"
    assert {"clientes", "pedidos", "titulos_receber", "titulos_vencidos"}.issubset(
        {t["name"] for t in saved_delphi_catalog["tables"]}
    )
    assert len(saved_delphi_catalog["embedded_queries"]) >= 3
    adapt_gaps_doc = read_yaml_file(Path(adapt_payload["gap_alerts_written_path"]))
    assert list(validator.iter_errors(adapt_gaps_doc)) == []

    # 3. Prova matemática por SHA-256 (P3): 0 bytes alterados no repositório Delphi fora de .reforge/.
    after_hashes = snapshot_directory_hashes(delphi_legacy_repo, exclude={".reforge"})
    assert after_hashes == before_hashes
