"""Testes de regressão do VB6Adapter (Marco M4.3) com fixtures cp1252, binários e prova SHA-256."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from typer.testing import CliRunner

from adapters.base import SourceAdapter
from adapters.registry import create_default_registry
from adapters.vb6.adapter import VB6Adapter
from adapters.vb6.parser import parse_frm_file, parse_vbp_file
from codesteer_reforge.cli import app
from tests.conftest import SCHEMAS_DIR, read_yaml_file, snapshot_directory_hashes

cli_runner = CliRunner()


def _load_rule_ledger_validator() -> Draft202012Validator:
    """Carrega o validador JSON Schema Draft 2020-12 oficial de schemas/rule-ledger.schema.json."""
    schema = json.loads((SCHEMAS_DIR / "rule-ledger.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _write_cp1252_crlf(path: Path, text: str) -> None:
    """Grava um arquivo de código VB6 em encoding cp1252 real com quebras CRLF típicas do Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    crlf_text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    raw = crlf_text.encode("cp1252")
    path.write_bytes(raw)


@pytest.fixture()
def vb6_legacy_repo(tmp_path: Path) -> Path:
    """Cria um repositório legado sintético VB6 realista em cp1252 com binários (.frx/.ocx/.rpt)."""
    repo = tmp_path / "erp-pedidos-vb6"
    repo.mkdir()

    # Projeto .vbp em cp1252 referenciando OCX externo (MSFLXGRD.OCX), forms, módulo e classe.
    vbp_content = (
        "Type=Exe\n"
        'Object={5E9E78A0-531B-11CF-91F6-C2863C385E30}#1.0#0; MSFLXGRD.OCX\n'
        'Reference=*\\G{00020430-0000-0000-C000-000000000046}#2.0#0#C:\\Windows\\System32\\stdole2.tlb#OLE Automation\n'
        "Form=forms\\frmLiberacaoPedido.frm\n"
        "Form=forms\\frmClientes.frm\n"
        "Module=modFinanceiro; modules\\modFinanceiro.bas\n"
        "Class=clsPedido; classes\\clsPedido.cls\n"
        'Startup="frmLiberacaoPedido"\n'
        'Title="Sistema de Liberação de Pedidos — Módulo Comercial"\n'
        'Name="SistemaPedidos"\n'
    )
    _write_cp1252_crlf(repo / "SistemaPedidos.vbp", vbp_content)

    # Formulário principal em cp1252 com árvore aninhada, acentos brasileiros, .frx, eventos e SQL.
    frm_liberacao = (
        "VERSION 5.00\n"
        'Object = "{5E9E78A0-531B-11CF-91F6-C2863C385E30}#1.0#0"; "MSFLXGRD.OCX"\n'
        "Begin VB.Form frmLiberacaoPedido\n"
        '   Caption         =   "Liberação de Pedidos — Controle de Crédito"\n'
        "   ClientHeight    =   6420\n"
        "   ClientWidth     =   9840\n"
        '   Icon            =   "frmLiberacaoPedido.frx":0000\n'
        "   Begin VB.Frame fraAprovacao\n"
        '      Caption         =   "Aprovação Gerencial"\n'
        "      Height          =   1815\n"
        "      Left            =   120\n"
        "      Top             =   120\n"
        "      Width           =   9495\n"
        "      Begin VB.TextBox txtDesconto\n"
        "         Height          =   315\n"
        "         Left            =   1680\n"
        "         Top             =   360\n"
        "         Width           =   1455\n"
        "      End\n"
        "      Begin VB.TextBox txtLimite\n"
        "         Height          =   315\n"
        "         Left            =   4800\n"
        "         Top             =   360\n"
        "         Width           =   1815\n"
        "      End\n"
        "      Begin VB.CommandButton cmdAprovar\n"
        '         Caption         =   "&Aprovar Liberação"\n'
        "         Height          =   435\n"
        "         Left            =   7320\n"
        "         Top             =   300\n"
        "         Width           =   1935\n"
        "      End\n"
        "   End\n"
        "   Begin MSFlexGridLib.MSFlexGrid grdItens\n"
        "      Height          =   3615\n"
        "      Left            =   120\n"
        "      Top             =   2160\n"
        "      Width           =   9495\n"
        "      BeginProperty Font\n"
        '         Name            =   "MS Sans Serif"\n'
        "         Size            =   8.25\n"
        "      EndProperty\n"
        "   End\n"
        "   Begin VB.Menu mnuArquivo\n"
        '      Caption         =   "&Arquivo"\n'
        "      Begin VB.Menu mnuSair\n"
        '         Caption         =   "Sai&r"\n'
        "      End\n"
        "   End\n"
        "End\n"
        'Attribute VB_Name = "frmLiberacaoPedido"\n'
        "Attribute VB_GlobalNameSpace = False\n"
        "Attribute VB_Creatable = False\n"
        "Option Explicit\n"
        "\n"
        "Private Sub Form_Load()\n"
        "    Dim sSql As String\n"
        '    \' Consulta de pedidos pendentes de liberação e limites de crédito\n'
        '    sSql = "SELECT p.id, p.valor_total, c.razao_social " & _\n'
        '           "FROM pedidos p INNER JOIN clientes c ON c.id = p.cliente_id " & _\n'
        '           "WHERE p.status = \'PENDENTE\'"\n'
        "End Sub\n"
        "\n"
        "Private Sub cmdAprovar_Click()\n"
        "    Dim sExec As String\n"
        "    ' Comentário que menciona FROM tabela_falsa_comentario não pode vazar\n"
        '    sExec = "EXEC sp_check_overdue @cliente_id = 42"\n'
        "End Sub\n"
        "\n"
        "Private Sub txtDesconto_LostFocus()\n"
        "    ' Recalcula margem após alteração do desconto concedido\n"
        "End Sub\n"
        "\n"
        "Private Sub txtLimite_Validate(Cancel As Boolean)\n"
        "    ' Validação determinística do limite de crédito\n"
        "End Sub\n"
        "\n"
        "Private Sub grdItens_DblClick()\n"
        "    ' Abre detalhamento do item selecionado na grade\n"
        "End Sub\n"
    )
    _write_cp1252_crlf(repo / "forms" / "frmLiberacaoPedido.frm", frm_liberacao)

    # Segundo formulário em cp1252 usando RecordSource = "clientes".
    frm_clientes = (
        "VERSION 5.00\n"
        "Begin VB.Form frmClientes\n"
        '   Caption         =   "Cadastro de Clientes — Situação Cadastral"\n'
        "   ClientHeight    =   4800\n"
        "   ClientWidth     =   7200\n"
        "   Begin VB.Data datClientes\n"
        '      Caption         =   "Clientes"\n'
        '      RecordSource    =   "clientes"\n'
        "   End\n"
        "   Begin VB.TextBox txtRazaoSocial\n"
        "      Height          =   315\n"
        "   End\n"
        "   Begin VB.CommandButton cmdSalvar\n"
        '      Caption         =   "&Salvar Alteração"\n'
        "   End\n"
        "End\n"
        'Attribute VB_Name = "frmClientes"\n'
        "Option Explicit\n"
        "\n"
        "Private Sub cmdSalvar_Click()\n"
        "    ' Persistência de atualização cadastral\n"
        "End Sub\n"
    )
    _write_cp1252_crlf(repo / "forms" / "frmClientes.frm", frm_clientes)

    # Módulo .bas em cp1252 com Attribute VB_Name e acentuação brasileira.
    mod_financeiro = (
        'Attribute VB_Name = "modFinanceiro"\n'
        "Option Explicit\n"
        "\n"
        "Public Function CalcularJurosMora(ByVal valor As Currency) As Currency\n"
        "    ' Regra de cobrança padrão para títulos vencidos há mais de 15 dias\n"
        "    CalcularJurosMora = valor * 0.02\n"
        "End Function\n"
    )
    _write_cp1252_crlf(repo / "modules" / "modFinanceiro.bas", mod_financeiro)

    # Classe .cls em cp1252 com Attribute VB_Name e acentuação brasileira.
    cls_pedido = (
        "VERSION 1.0 CLASS\n"
        "BEGIN\n"
        "  MultiUse = -1  'True\n"
        "END\n"
        'Attribute VB_Name = "clsPedido"\n'
        "Option Explicit\n"
        "\n"
        "Public Function DescricaoSituacao() As String\n"
        '    DescricaoSituacao = "Aguardando aprovação de crédito"\n'
        "End Function\n"
    )
    _write_cp1252_crlf(repo / "classes" / "clsPedido.cls", cls_pedido)

    # Binários simulados sem fonte legível (.frx, .ocx e relatório Crystal Reports .rpt).
    (repo / "forms" / "frmLiberacaoPedido.frx").write_bytes(b"\x00\x00\x01\x00\xff\xfeVB6FRXBIN")
    components_dir = repo / "components"
    components_dir.mkdir(parents=True, exist_ok=True)
    (components_dir / "CustomGrid.ocx").write_bytes(b"MZ\x90\x00\x03\x00\x00\x00OCXBIN")
    reports_dir = repo / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "RelatorioPedidos.rpt").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1CRYSTALRPT")

    return repo


def test_vb6_adapter_auto_detection_via_default_registry(
    vb6_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Detecta automaticamente projeto VB6 via create_default_registry() com confiança >= 0.95."""
    registry = create_default_registry()
    best_adapter, detection = registry.detect_best(vb6_legacy_repo)

    assert isinstance(best_adapter, SourceAdapter)
    assert isinstance(best_adapter, VB6Adapter)
    assert best_adapter.name == "vb6"
    assert detection.matched is True
    assert detection.confidence >= 0.95
    assert detection.requires_staging is True
    assert "vb6" in detection.detected_languages
    assert any("binário" in warning.lower() for warning in detection.warnings)
    assert any("cp1252" in warning.lower() for warning in detection.warnings)

    # Diretório inexistente ou não-VB6 não deve dar match no VB6Adapter.
    vb6_adapter = VB6Adapter()
    missing_res = vb6_adapter.detect(tmp_path / "does-not-exist")
    assert missing_res.matched is False
    assert missing_res.confidence == pytest.approx(0.0)

    empty_dir = tmp_path / "empty-dir"
    empty_dir.mkdir()
    empty_res = vb6_adapter.detect(empty_dir)
    assert empty_res.matched is False
    assert empty_res.confidence == pytest.approx(0.0)


def test_vb6_preprocess_cp1252_to_utf8_preserves_accents_line_counts_and_unreadable_binaries(
    vb6_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Converte cp1252 -> UTF-8 em staging preservando acentos, linhas exatas e binários GAP."""
    text_rel_paths = [
        "SistemaPedidos.vbp",
        "forms/frmLiberacaoPedido.frm",
        "forms/frmClientes.frm",
        "modules/modFinanceiro.bas",
        "classes/clsPedido.cls",
    ]

    # Confirma que os arquivos originais estão de fato em cp1252 não-UTF8 antes do staging.
    orig_line_counts: dict[str, int] = {}
    for rel in text_rel_paths:
        raw = (vb6_legacy_repo / rel).read_bytes()
        with pytest.raises(UnicodeDecodeError):
            raw.decode("utf-8")
        orig_text = raw.decode("cp1252")
        orig_line_counts[rel] = len(orig_text.splitlines())

    adapter = VB6Adapter()
    staging_dir = tmp_path / "reforge-staging"

    # Proteção P3: staging_dir nunca pode coincidir com o repositório legado.
    with pytest.raises(ValueError, match="staging"):
        adapter.preprocess(vb6_legacy_repo, vb6_legacy_repo)

    artifacts = adapter.preprocess(vb6_legacy_repo, staging_dir)
    assert artifacts.working_root == staging_dir.resolve()
    assert set(artifacts.converted_files.keys()) == set(text_rel_paths)

    for rel in text_rel_paths:
        staged_file = Path(artifacts.converted_files[rel])
        assert staged_file.is_file()
        assert staged_file.is_relative_to(staging_dir.resolve())
        staged_text = staged_file.read_text(encoding="utf-8")
        assert len(staged_text.splitlines()) == orig_line_counts[rel], (
            f"Contagem de linhas divergiu em {rel}: "
            f"orig={orig_line_counts[rel]}, staged={len(staged_text.splitlines())}"
        )

    # Verifica acentuação brasileira preservada em UTF-8.
    staged_frm = (staging_dir / "forms" / "frmLiberacaoPedido.frm").read_text(encoding="utf-8")
    assert "Liberação de Pedidos — Controle de Crédito" in staged_frm
    assert "Aprovação Gerencial" in staged_frm

    staged_vbp = (staging_dir / "SistemaPedidos.vbp").read_text(encoding="utf-8")
    vbp_meta = parse_vbp_file(staged_vbp)
    assert vbp_meta["project_name"] == "SistemaPedidos"
    assert "MSFLXGRD.OCX" in vbp_meta["object_references"]
    assert "forms/frmLiberacaoPedido.frm" in vbp_meta["forms"]
    assert "modules/modFinanceiro.bas" in vbp_meta["modules"]
    assert "classes/clsPedido.cls" in vbp_meta["classes"]

    # Verifica marcação automática de .frx, .ocx, .rpt e OCX externo declarado no .vbp.
    expected_unreadable = {
        "forms/frmLiberacaoPedido.frx",
        "components/CustomGrid.ocx",
        "reports/RelatorioPedidos.rpt",
        "ocx:MSFLXGRD.OCX",
    }
    assert expected_unreadable.issubset(set(artifacts.unreadable_binaries))


def test_vb6_extract_ui_inventory_screens_controls_handlers_and_sql(
    vb6_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Extrai SCR-001/SCR-002 com títulos UTF-8, contagem de controles, handlers e tabelas SQL."""
    adapter = VB6Adapter()
    artifacts = adapter.preprocess(vb6_legacy_repo, tmp_path / "staging")
    screens = adapter.extract_ui_inventory(artifacts.working_root)

    assert len(screens) == 2
    assert [screen.screen_id for screen in screens] == ["SCR-001", "SCR-002"]

    by_path = {screen.source_path: screen for screen in screens}

    # SCR-001: forms/frmClientes.frm (ordem POSIX determinística).
    clientes = by_path["forms/frmClientes.frm"]
    assert clientes.screen_id == "SCR-001"
    assert clientes.title == "Cadastro de Clientes — Situação Cadastral"
    assert clientes.component_count == 3  # datClientes, txtRazaoSocial, cmdSalvar
    assert clientes.event_handlers == ["cmdSalvar_Click"]
    assert clientes.referenced_tables == ["clientes"]

    # SCR-002: forms/frmLiberacaoPedido.frm.
    liberacao = by_path["forms/frmLiberacaoPedido.frm"]
    assert liberacao.screen_id == "SCR-002"
    assert liberacao.title == "Liberação de Pedidos — Controle de Crédito"
    # fraAprovacao, txtDesconto, txtLimite, cmdAprovar, grdItens, mnuArquivo, mnuSair
    assert liberacao.component_count == 7
    assert liberacao.event_handlers == [
        "Form_Load",
        "cmdAprovar_Click",
        "grdItens_DblClick",
        "txtDesconto_LostFocus",
        "txtLimite_Validate",
    ]
    assert liberacao.referenced_tables == ["clientes", "pedidos", "sp_check_overdue"]
    assert "tabela_falsa_comentario" not in liberacao.referenced_tables

    # Verifica também extração de referências .frx e ActiveX no parser de .frm.
    staged_frm = (artifacts.working_root / "forms" / "frmLiberacaoPedido.frm").read_text(
        encoding="utf-8"
    )
    parsed_frm = parse_frm_file(staged_frm, "forms/frmLiberacaoPedido.frm")
    assert "frmLiberacaoPedido.frx" in parsed_frm["frx_references"]
    assert "MSFLXGRD.OCX" in parsed_frm["activex_references"]


def test_vb6_cli_init_and_adapt_write_valid_inventory_gaps_schema_and_sha256_immutability(
    vb6_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Valida CLI init/adapt, schemas JSON Draft 2020-12 de GAPs e imutabilidade SHA-256 (P3)."""
    before_hashes = snapshot_directory_hashes(vb6_legacy_repo, exclude={".reforge"})
    # 5 arquivos texto cp1252 + 3 binários (.frx, .ocx, .rpt) = 8 arquivos originais.
    assert len(before_hashes) == 8

    # 1. codesteer-reforge init --repo <vb6_repo> --write-inventory --json
    init_res = cli_runner.invoke(
        app,
        ["init", "--repo", str(vb6_legacy_repo), "--write-inventory", "--json"],
    )
    assert init_res.exit_code == 0, init_res.output
    init_payload: dict[str, Any] = json.loads(init_res.stdout)

    assert init_payload["state"]["adapter"] == "vb6"
    assert init_payload["adapter_detection"]["adapter_name"] == "vb6"
    assert init_payload["adapter_detection"]["confidence"] >= 0.95
    assert init_payload["adapter_detection"]["requires_staging"] is True
    assert init_payload["screen_count"] == 2

    inventory_path = Path(init_payload["inventory_written_path"])
    gaps_path = Path(init_payload["gap_alerts_written_path"])
    reforge_dir = (vb6_legacy_repo / ".reforge").resolve()
    assert inventory_path == reforge_dir / "discovery" / "legacy-screens.yaml"
    assert gaps_path == reforge_dir / "discovery" / "unreadable-binaries-gaps.yaml"
    assert inventory_path.is_file()
    assert gaps_path.is_file()

    # Valida discovery/legacy-screens.yaml gerado.
    saved_inventory = read_yaml_file(inventory_path)
    assert saved_inventory["version"] == 1
    assert saved_inventory["adapter"] == "vb6"
    assert saved_inventory["screen_count"] == 2
    assert len(saved_inventory["screens"]) == 2
    titles = {s["title"] for s in saved_inventory["screens"]}
    assert "Liberação de Pedidos — Controle de Crédito" in titles
    assert "Cadastro de Clientes — Situação Cadastral" in titles
    assert {
        "forms/frmLiberacaoPedido.frx",
        "components/CustomGrid.ocx",
        "reports/RelatorioPedidos.rpt",
        "ocx:MSFLXGRD.OCX",
    }.issubset(set(saved_inventory["unreadable_binaries"]))

    # Valida discovery/unreadable-binaries-gaps.yaml 100% contra schemas/rule-ledger.schema.json.
    gaps_doc = read_yaml_file(gaps_path)
    validator = _load_rule_ledger_validator()
    schema_errors = list(validator.iter_errors(gaps_doc))
    assert schema_errors == [], f"Violações de rule-ledger.schema.json: {schema_errors}"
    assert len(gaps_doc["rules"]) == 4
    assert all(rule["confidence"] == "GAP" for rule in gaps_doc["rules"])
    gap_locations = {rule["origin"]["location"] for rule in gaps_doc["rules"]}
    assert gap_locations == {
        "components/CustomGrid.ocx:binary",
        "forms/frmLiberacaoPedido.frx:binary",
        "ocx:MSFLXGRD.OCX:binary",
        "reports/RelatorioPedidos.rpt:binary",
    }

    # 2. codesteer-reforge adapt --repo <vb6_repo> --write-inventory --json (também em saída isolada)
    external_out = tmp_path / "external-vb6-reforge"
    adapt_res = cli_runner.invoke(
        app,
        [
            "adapt",
            "--repo",
            str(vb6_legacy_repo),
            "--output",
            str(external_out),
            "--write-inventory",
            "--json",
        ],
    )
    assert adapt_res.exit_code == 0, adapt_res.output
    adapt_payload: dict[str, Any] = json.loads(adapt_res.stdout)
    assert adapt_payload["adapter"] == "vb6"
    assert adapt_payload["inventory"]["screen_count"] == 2
    assert Path(adapt_payload["inventory_written_path"]).is_relative_to(external_out.resolve())
    assert Path(adapt_payload["data_catalog_path"]).is_relative_to(external_out.resolve())
    assert Path(adapt_payload["surface_path"]).is_relative_to(external_out.resolve())
    saved_vb6_catalog = read_yaml_file(Path(adapt_payload["data_catalog_path"]))
    assert saved_vb6_catalog["source_adapter"] == "vb6"
    assert {"clientes", "pedidos"}.issubset({t["name"] for t in saved_vb6_catalog["tables"]})
    adapt_gaps_doc = read_yaml_file(Path(adapt_payload["gap_alerts_written_path"]))
    assert list(validator.iter_errors(adapt_gaps_doc)) == []

    # 3. Prova matemática por SHA-256 (P3): 0 bytes alterados no repositório VB6 fora de .reforge/.
    after_hashes = snapshot_directory_hashes(vb6_legacy_repo, exclude={".reforge"})
    assert after_hashes == before_hashes
