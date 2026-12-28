"""Testes unitários e de integração do extrator de dados As-Is e geradores To-Be."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from adapters.default_atlas import DefaultAtlasAdapter
from adapters.delphi.adapter import DelphiAdapter
from adapters.vb6.adapter import VB6Adapter
from scripts import data_extractor
from scripts.data_extractor import (
    extract_static_data_catalog,
    generate_target_schema_sql,
    render_data_dictionary_markdown,
    render_data_lineage_markdown,
)
from tests.conftest import SCHEMAS_DIR


def _load_schema_validator(schema_filename: str) -> Draft202012Validator:
    """Carrega um validador JSON Schema Draft 2020-12 oficial do diretório schemas/."""
    schema = json.loads((SCHEMAS_DIR / schema_filename).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _assert_valid_against_schema(payload: dict[str, Any], schema_filename: str) -> None:
    """Falha explicitamente se `payload` violar qualquer regra do JSON Schema informado."""
    validator = _load_schema_validator(schema_filename)
    errors = list(validator.iter_errors(payload))
    assert errors == [], f"Violações de {schema_filename}: {[e.message for e in errors]}"


def test_extract_static_data_catalog_full_sql_ddl_and_schema_validation(tmp_path: Path) -> None:
    """Extrai CREATE TABLE, ALTER TABLE, INDEX, VIEW, PROCEDURE, TRIGGER e valida JSON Schema."""
    repo = tmp_path / "legacy-sql-erp"
    db_dir = repo / "db"
    mig_dir = repo / "db" / "migrations"
    mig_dir.mkdir(parents=True)

    (db_dir / "schema.sql").write_text(
        """
-- Esquema legado de faturamento e controle de credito
CREATE TABLE public.customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tax_id VARCHAR(32) NOT NULL UNIQUE,
    credit_limit NUMERIC(14, 2) NOT NULL DEFAULT 0.00 CHECK (credit_limit >= 0),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE public.orders (
    id BIGSERIAL PRIMARY KEY,
    customer_id UUID NOT NULL,
    order_code VARCHAR(24) NOT NULL,
    total_amount NUMERIC(14, 2) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    CONSTRAINT uq_orders_code UNIQUE (order_code),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id)
        REFERENCES public.customers (id) ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT chk_orders_total CHECK (total_amount >= 0)
);

CREATE UNIQUE INDEX idx_orders_customer_active
    ON public.orders (customer_id, order_code)
    WHERE status <> 'CANCELLED';

CREATE OR REPLACE VIEW v_pending_orders AS
SELECT o.id, o.order_code, o.total_amount, c.tax_id
FROM public.orders o
INNER JOIN public.customers c ON c.id = o.customer_id
WHERE o.status = 'PENDING';

CREATE OR REPLACE PROCEDURE sp_approve_order(p_order_id BIGINT, p_actor VARCHAR(60))
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE public.orders SET status = 'APPROVED' WHERE id = p_order_id;
    INSERT INTO approval_audit_log (order_id, actor_name)
    SELECT id, p_actor FROM public.orders WHERE id = p_order_id;
END;
$$;

CREATE TRIGGER trg_orders_audit
AFTER UPDATE ON public.orders
FOR EACH ROW
EXECUTE FUNCTION fn_log_order_change();
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (mig_dir / "0002_add_override_reason.sql").write_text(
        """
ALTER TABLE public.orders
    ADD COLUMN override_reason VARCHAR(250),
    ADD CONSTRAINT chk_orders_status CHECK (status IN ('PENDING', 'APPROVED', 'CANCELLED'));
""".strip()
        + "\n",
        encoding="utf-8",
    )

    catalog = extract_static_data_catalog(repo, project="legacy-sql-erp")
    _assert_valid_against_schema(catalog, "data-catalog.schema.json")

    assert catalog["version"] == 1
    assert catalog["project"] == "legacy-sql-erp"
    assert catalog["sql_dialect"] == "postgresql"

    tables_by_name = {t["name"]: t for t in catalog["tables"]}
    assert set(tables_by_name.keys()) == {"customers", "orders"}

    customers = tables_by_name["customers"]
    assert customers["schema"] == "public"
    assert customers["origin"]["source"] == "sql_ddl"
    assert customers["primary_key"] == ["id"]
    cust_cols = {c["name"]: c for c in customers["columns"]}
    assert cust_cols["tax_id"]["canonical_type"] == "string"
    assert cust_cols["tax_id"]["length"] == 32
    assert cust_cols["tax_id"]["nullable"] is False
    assert cust_cols["credit_limit"]["canonical_type"] == "decimal"
    assert cust_cols["credit_limit"]["precision"] == 14
    assert cust_cols["credit_limit"]["scale"] == 2
    assert cust_cols["active"]["default"] is True

    orders = tables_by_name["orders"]
    ord_cols = {c["name"]: c for c in orders["columns"]}
    assert "override_reason" in ord_cols
    assert ord_cols["override_reason"]["length"] == 250
    assert ord_cols["customer_id"]["fk_target"] == "customers.id"
    assert len(orders["foreign_keys"]) == 1
    assert orders["foreign_keys"][0]["on_delete"] == "CASCADE"
    assert orders["foreign_keys"][0]["on_update"] == "RESTRICT"
    assert len(orders["unique_constraints"]) == 1
    assert len(orders["check_constraints"]) == 2
    assert len(orders["indexes"]) == 1
    assert orders["indexes"][0]["unique"] is True
    assert "CANCELLED" in orders["indexes"][0]["where"]

    assert len(catalog["views"]) == 1
    assert catalog["views"][0]["name"] == "v_pending_orders"
    assert set(catalog["views"][0]["referenced_tables"]) == {"customers", "orders"}

    progs_by_name = {p["name"]: p for p in catalog["programmables"]}
    assert "sp_approve_order" in progs_by_name
    assert progs_by_name["sp_approve_order"]["kind"] == "procedure"
    assert len(progs_by_name["sp_approve_order"]["parameters"]) == 2
    assert "orders" in progs_by_name["sp_approve_order"]["tables_read"]
    assert set(progs_by_name["sp_approve_order"]["tables_written"]) == {
        "approval_audit_log",
        "orders",
    }
    assert "trg_orders_audit" in progs_by_name
    assert progs_by_name["trg_orders_audit"]["kind"] == "trigger"
    assert "orders" in progs_by_name["trg_orders_audit"]["tables_written"]


def test_extract_static_data_catalog_prisma_and_orm_models(tmp_path: Path) -> None:
    """Extrai models, enums, tipos @db.*, PKs, FKs e índices de schema.prisma validando schema."""
    repo = tmp_path / "prisma-app"
    prisma_dir = repo / "prisma"
    prisma_dir.mkdir(parents=True)

    (prisma_dir / "schema.prisma").write_text(
        """
enum OrderStatus {
  PENDING
  APPROVED
  REJECTED
}

model Customer {
  id          String   @id @default(uuid()) @db.Uuid
  taxId       String   @unique @map("tax_id") @db.VarChar(32)
  creditLimit Decimal  @map("credit_limit") @db.Decimal(14, 2)
  orders      Order[]

  @@map("customers")
}

model Order {
  id          Int         @id @default(autoincrement())
  customerId  String      @map("customer_id") @db.Uuid
  totalAmount Decimal     @map("total_amount") @db.Decimal(14, 2)
  status      OrderStatus @default(PENDING)
  notes       String?     @db.Text
  customer    Customer    @relation(fields: [customerId], references: [id], onDelete: Cascade)

  @@index([customerId, status])
  @@map("orders")
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    catalog = extract_static_data_catalog(repo, project="prisma-app")
    _assert_valid_against_schema(catalog, "data-catalog.schema.json")

    by_name = {t["name"]: t for t in catalog["tables"]}
    assert set(by_name.keys()) == {"customers", "orders"}

    customers = by_name["customers"]
    assert customers["origin"]["source"] == "orm_model"
    assert customers["primary_key"] == ["id"]
    cust_cols = {c["name"]: c for c in customers["columns"]}
    assert cust_cols["tax_id"]["length"] == 32
    assert cust_cols["credit_limit"]["precision"] == 14
    assert cust_cols["credit_limit"]["scale"] == 2

    orders = by_name["orders"]
    ord_cols = {c["name"]: c for c in orders["columns"]}
    assert ord_cols["status"]["canonical_type"] == "enum"
    assert ord_cols["notes"]["nullable"] is True
    assert ord_cols["customer_id"]["fk_target"] == "customers.id"
    assert orders["foreign_keys"][0]["on_delete"] == "CASCADE"
    assert len(orders["indexes"]) == 1
    assert orders["indexes"][0]["columns"] == ["customer_id", "status"]


def test_target_schema_sql_topological_order_filter_and_markdown_renderers() -> None:
    """Valida ordenação topológica de FKs, execução SQLite, delta por slice e Markdowns To-Be."""
    # Declaramos intencionalmente na ordem inversa (order_items -> orders -> customers)
    # para provar que generate_target_schema_sql reordena topologicamente.
    target_model: dict[str, Any] = {
        "version": 1,
        "project": "order-release-v2",
        "sql_dialect": "postgresql",
        "tables": [
            {
                "name": "order_items",
                "bounded_context": "orders",
                "description": "Itens detalhados de cada pedido B2B.",
                "columns": [
                    {"name": "id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "order_id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "sku", "logical_type": "string", "sql_type": "VARCHAR(40)", "length": 40, "nullable": False},
                    {"name": "quantity", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False, "default": 1},
                    {
                        "name": "line_total",
                        "logical_type": "decimal",
                        "sql_type": "NUMERIC(14,2)",
                        "precision": 14,
                        "scale": 2,
                        "nullable": False,
                        "derived_formula": "quantity * unit_price",
                        "description": "Valor total da linha após desconto.",
                    },
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {
                        "name": "fk_order_items_order",
                        "columns": ["order_id"],
                        "ref_table": "orders",
                        "ref_columns": ["id"],
                        "on_delete": "CASCADE",
                    }
                ],
                "indexes": [
                    {"name": "idx_order_items_order", "columns": ["order_id"], "unique": False}
                ],
            },
            {
                "name": "orders",
                "bounded_context": "orders",
                "description": "Pedidos sujeitos à liberação de crédito.",
                "columns": [
                    {"name": "id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "customer_id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "code", "logical_type": "string", "sql_type": "VARCHAR(24)", "length": 24, "nullable": False},
                    {"name": "total_amount", "logical_type": "decimal", "sql_type": "NUMERIC(14,2)", "precision": 14, "scale": 2, "nullable": False, "default": 0},
                    {"name": "status", "logical_type": "enum", "sql_type": "VARCHAR(20)", "length": 20, "nullable": False, "default": "PENDING", "allowed_values": ["PENDING", "APPROVED", "REJECTED"]},
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {
                        "name": "fk_orders_customer",
                        "columns": ["customer_id"],
                        "ref_table": "customers",
                        "ref_columns": ["id"],
                        "on_delete": "RESTRICT",
                        "on_update": "NO ACTION",
                    }
                ],
                "unique_constraints": [{"name": "uq_orders_code", "columns": ["code"]}],
                "check_constraints": [{"name": "chk_orders_total", "expression": "total_amount >= 0"}],
                "indexes": [
                    {
                        "name": "idx_orders_pending",
                        "columns": ["customer_id", "status"],
                        "unique": False,
                        "where": "status = 'PENDING'",
                    }
                ],
            },
            {
                "name": "customers",
                "bounded_context": "credit",
                "description": "Cadastro mestre de clientes B2B.",
                "columns": [
                    {"name": "id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "tax_id", "logical_type": "string", "sql_type": "VARCHAR(32)", "length": 32, "nullable": False},
                    {"name": "credit_limit", "logical_type": "decimal", "sql_type": "NUMERIC(14,2)", "precision": 14, "scale": 2, "nullable": False, "default": 0},
                ],
                "primary_key": ["id"],
                "unique_constraints": [{"name": "uq_customers_tax_id", "columns": ["tax_id"]}],
            },
        ],
        "views_and_projections": [
            {
                "name": "v_pending_order_queue",
                "kind": "view",
                "source_tables": ["orders", "customers"],
                "sql_definition": (
                    "SELECT o.id, o.code, o.total_amount, c.tax_id "
                    "FROM orders o INNER JOIN customers c ON c.id = o.customer_id "
                    "WHERE o.status = 'PENDING'"
                ),
            }
        ],
        "column_lineage": [
            {
                "legacy_table": "clientes",
                "legacy_column": "cnpj",
                "verdict": "MAP_DIRECT",
                "target_table": "customers",
                "target_column": "tax_id",
                "rationale": "Preserva identificador fiscal com normalização de nome.",
            },
            {
                "legacy_table": "pedidos",
                "legacy_column": "valor_total",
                "verdict": "TRANSFORM",
                "target_table": "orders",
                "target_column": "total_amount",
                "transformation_rule": "CAST(valor_total AS NUMERIC(14,2))",
                "intended_divergence_id": "DIV-001",
                "rationale": "Padroniza precisão monetária em 2 casas decimais.",
            },
            {
                "legacy_table": "pedidos",
                "legacy_column": "flag_legado_obs",
                "verdict": "RETIRE_DATA",
                "target_table": None,
                "target_column": None,
                "approved_by": "Gate 1 (Diretoria Comercial)",
                "rationale": "Indicador obsoleto de impressão matricial.",
            },
            {
                "legacy_table": None,
                "legacy_column": None,
                "verdict": "NEW_FIELD",
                "target_table": "order_items",
                "target_column": "line_total",
                "rationale": "Materializa total da linha para auditoria rápida.",
            },
        ],
    }

    _assert_valid_against_schema(target_model, "target-data-model.schema.json")

    full_ddl = generate_target_schema_sql(target_model)
    pos_customers = full_ddl.index("CREATE TABLE customers (")
    pos_orders = full_ddl.index("CREATE TABLE orders (")
    pos_items = full_ddl.index("CREATE TABLE order_items (")
    pos_view = full_ddl.index("CREATE OR REPLACE VIEW v_pending_order_queue AS")
    assert pos_customers < pos_orders < pos_items < pos_view
    assert "ON DELETE RESTRICT ON UPDATE NO ACTION" in full_ddl
    assert "CREATE INDEX idx_orders_pending ON orders (customer_id, status) WHERE status = 'PENDING';" in full_ddl
    assert "CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED'))" in full_ddl

    # Prova que o DDL gerado é sintaticamente válido e executável em banco SQL real (SQLite).
    sqlite_ddl = full_ddl.replace("CREATE OR REPLACE VIEW", "CREATE VIEW")
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(sqlite_ddl)
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') ORDER BY name;"
        )
        created_objects = [row[0] for row in cur.fetchall()]
        assert created_objects == [
            "customers",
            "order_items",
            "orders",
            "v_pending_order_queue",
        ]
    finally:
        conn.close()

    # Delta filtrado para fatia de clientes (exclui order_items e a view dependente de orders).
    delta_ddl = generate_target_schema_sql(target_model, table_filter={"customers"})
    assert "Slice Delta (customers)" in delta_ddl
    assert "CREATE TABLE customers (" in delta_ddl
    assert "CREATE TABLE orders (" not in delta_ddl
    assert "v_pending_order_queue" not in delta_ddl

    # Dicionário Markdown e Linhagem Markdown.
    dict_md = render_data_dictionary_markdown(target_model)
    assert "# Dicionário de Dados — order-release-v2" in dict_md
    assert "## `orders`" in dict_md
    assert "`NUMERIC(14,2)`" in dict_md
    assert "`quantity * unit_price`" in dict_md
    assert "### `v_pending_order_queue` (`view`)" in dict_md

    lineage_md = render_data_lineage_markdown(target_model)
    assert "# Linhagem de Dados (As-Is → To-Be) — order-release-v2" in lineage_md
    assert "`clientes.cnpj`" in lineage_md
    assert "`customers.tax_id`" in lineage_md
    assert "`DIV-001`" in lineage_md
    assert "`RETIRE_DATA`" in lineage_md
    assert "`NEW_FIELD`" in lineage_md


def test_data_extractor_cli_standalone_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Executa CLI standalone de scripts/data_extractor.py com --json e valida schema."""
    repo = tmp_path / "cli-sql-repo"
    repo.mkdir()
    (repo / "init.sql").write_text(
        "CREATE TABLE items (id INT PRIMARY KEY, sku VARCHAR(32) NOT NULL);\n",
        encoding="utf-8",
    )

    rc = data_extractor.main(["--repo", str(repo), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    _assert_valid_against_schema(payload, "data-catalog.schema.json")
    assert [t["name"] for t in payload["tables"]] == ["items"]


def test_default_atlas_extract_data_inventory_excludes_rest_endpoints(
    synthetic_legacy_repo: Path,
) -> None:
    """Garante que DefaultAtlasAdapter nunca coloca endpoints `/api/...` como tabelas SQL."""
    adapter = DefaultAtlasAdapter()
    catalog = adapter.extract_data_inventory(synthetic_legacy_repo, project="synthetic-b2b")
    _assert_valid_against_schema(catalog, "data-catalog.schema.json")

    table_names = [t["name"] for t in catalog["tables"]]
    assert all(not name.startswith("/api/") for name in table_names)
    assert "orders" in table_names
    assert "customers" in table_names
    assert "overdue_invoices" in table_names
    assert len(catalog["embedded_queries"]) >= 4
    for query in catalog["embedded_queries"]:
        assert all(not tbl.startswith("/api/") for tbl in query["tables"])


def test_vb6_deep_data_extraction_bindings_bas_cls_adodb_and_sql(tmp_path: Path) -> None:
    """Extrai DataField/MaxLength/DataFormat de .frm, SQL/ADODB de .bas/.cls e mescla com .sql."""
    repo = tmp_path / "vb6-data-repo"
    (repo / "forms").mkdir(parents=True)
    (repo / "modules").mkdir(parents=True)
    (repo / "classes").mkdir(parents=True)
    (repo / "db").mkdir(parents=True)

    (repo / "db" / "legacy.sql").write_text(
        "CREATE TABLE clientes (id INT PRIMARY KEY, razao_social VARCHAR(120) NOT NULL);\n",
        encoding="utf-8",
    )
    (repo / "forms" / "frmClientes.frm").write_text(
        'VERSION 5.00\n'
        'Begin VB.Form frmClientes\n'
        '   Caption         =   "Clientes"\n'
        '   Begin VB.Data datClientes\n'
        '      RecordSource    =   "clientes"\n'
        '   End\n'
        '   Begin VB.TextBox txtRazao\n'
        '      DataSource      =   "datClientes"\n'
        '      DataField       =   "razao_social"\n'
        '      MaxLength       =   120\n'
        '   End\n'
        '   Begin VB.TextBox txtLimite\n'
        '      DataSource      =   "datClientes"\n'
        '      DataField       =   "limite_credito"\n'
        '      MaxLength       =   18\n'
        '      BeginProperty DataFormat\n'
        '         Type            =   1\n'
        '         Format          =   "#,##0.00"\n'
        '      EndProperty\n'
        '   End\n'
        'End\n'
        'Attribute VB_Name = "frmClientes"\n'
        'Private Sub Form_Load()\n'
        'End Sub\n',
        encoding="utf-8",
    )
    (repo / "modules" / "modPedidos.bas").write_text(
        'Attribute VB_Name = "modPedidos"\n'
        'Public Sub AprovarPedido(ByVal id As Long)\n'
        '    Dim cmd As New ADODB.Command\n'
        '    cmd.CommandType = adCmdStoredProc\n'
        '    cmd.CommandText = "sp_liberar_pedido"\n'
        '    Dim sSql As String\n'
        '    sSql = "UPDATE pedidos SET status = \'APROVADO\' WHERE id = " & id\n'
        'End Sub\n',
        encoding="utf-8",
    )
    (repo / "classes" / "clsCredito.cls").write_text(
        'Attribute VB_Name = "clsCredito"\n'
        'Public Function BuscarTitulos() As String\n'
        '    BuscarTitulos = "SELECT * FROM titulos_atraso WHERE dias > 15"\n'
        'End Function\n',
        encoding="utf-8",
    )

    adapter = VB6Adapter()
    catalog = adapter.extract_data_inventory(repo, project="vb6-data-repo")
    _assert_valid_against_schema(catalog, "data-catalog.schema.json")

    by_table = {t["name"]: t for t in catalog["tables"]}
    assert {"clientes", "pedidos", "titulos_atraso"}.issubset(set(by_table.keys()))

    # DDL + DataField/MaxLength/DataFormat mesclados na tabela clientes sem perder colunas.
    clientes_cols = {c["name"]: c for c in by_table["clientes"]["columns"]}
    assert clientes_cols["razao_social"]["length"] == 120
    assert "MaxLength=120" in clientes_cols["razao_social"]["notes"]
    assert "limite_credito" in clientes_cols
    assert clientes_cols["limite_credito"]["canonical_type"] == "decimal"
    assert clientes_cols["limite_credito"]["length"] == 18
    assert "DataFormat=#,##0.00" in clientes_cols["limite_credito"]["notes"]

    # Stored procedure ADODB.Command capturada.
    proc_names = {p["name"] for p in catalog["programmables"]}
    assert "sp_liberar_pedido" in proc_names
    assert any(q["kind"] == "update" and "pedidos" in q["tables"] for q in catalog["embedded_queries"])
    assert any(q["kind"] == "select" and "titulos_atraso" in q["tables"] for q in catalog["embedded_queries"])


def test_delphi_deep_data_extraction_tfields_datamodule_and_standalone_pas(tmp_path: Path) -> None:
    """Extrai TStringField/TBCDField/LookupDataSet de TDataModule .dfm e SQL de .pas sem form."""
    repo = tmp_path / "delphi-data-repo"
    (repo / "dm").mkdir(parents=True)
    (repo / "dao").mkdir(parents=True)
    (repo / "sql").mkdir(parents=True)

    (repo / "sql" / "base.sql").write_text(
        "CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome VARCHAR(100) NOT NULL);\n",
        encoding="utf-8",
    )
    (repo / "dm" / "uDmVendas.dfm").write_text(
        "object dmVendas: TdmVendas\n"
        "  object qryClientes: TFDQuery\n"
        "    SQL.Strings = (\n"
        "      'SELECT id, nome'\n"
        "      'FROM clientes')\n"
        "  end\n"
        "  object qryPedidos: TFDQuery\n"
        "    SQL.Strings = (\n"
        "      'SELECT id, codigo, cliente_id, valor_total, ativo, criado_em'\n"
        "      'FROM pedidos')\n"
        "    object qryPedidosCODIGO: TStringField\n"
        "      FieldName = 'codigo'\n"
        "      Required = True\n"
        "      Size = 32\n"
        "    end\n"
        "    object qryPedidosVALOR_TOTAL: TBCDField\n"
        "      FieldName = 'valor_total'\n"
        "      Required = True\n"
        "      Precision = 14\n"
        "      Size = 2\n"
        "    end\n"
        "    object qryPedidosATIVO: TBooleanField\n"
        "      FieldName = 'ativo'\n"
        "    end\n"
        "    object qryPedidosCRIADO_EM: TDateTimeField\n"
        "      FieldName = 'criado_em'\n"
        "    end\n"
        "    object qryPedidosCLIENTE_NOME: TStringField\n"
        "      FieldName = 'cliente_nome'\n"
        "      KeyFields = 'cliente_id'\n"
        "      LookupDataSet = qryClientes\n"
        "      LookupKeyFields = 'id'\n"
        "      Size = 100\n"
        "    end\n"
        "  end\n"
        "end\n",
        encoding="utf-8",
    )
    # Unit .pas de negócio/DAO SEM .dfm homônimo.
    (repo / "dao" / "uAuditDao.pas").write_text(
        "unit uAuditDao;\n"
        "interface\n"
        "implementation\n"
        "procedure RegistrarAuditoria;\n"
        "var q: string;\n"
        "begin\n"
        "  q := 'INSERT INTO auditoria_liberacoes (pedido_id, motivo) VALUES (:id, :m)';\n"
        "end;\n"
        "end.\n",
        encoding="utf-8",
    )

    adapter = DelphiAdapter()
    catalog = adapter.extract_data_inventory(repo, project="delphi-data-repo")
    _assert_valid_against_schema(catalog, "data-catalog.schema.json")

    by_table = {t["name"]: t for t in catalog["tables"]}
    assert {"clientes", "pedidos", "auditoria_liberacoes"}.issubset(set(by_table.keys()))

    pedidos = by_table["pedidos"]
    p_cols = {c["name"]: c for c in pedidos["columns"]}
    assert p_cols["codigo"]["canonical_type"] == "string"
    assert p_cols["codigo"]["length"] == 32
    assert p_cols["codigo"]["nullable"] is False

    assert p_cols["valor_total"]["canonical_type"] == "decimal"
    assert p_cols["valor_total"]["precision"] == 14
    assert p_cols["valor_total"]["scale"] == 2
    assert p_cols["valor_total"]["nullable"] is False

    assert p_cols["ativo"]["canonical_type"] == "boolean"
    assert p_cols["criado_em"]["canonical_type"] == "timestamp"
    assert "LookupDataSet=qryClientes" in p_cols["cliente_nome"]["notes"]

    # FK inferida do LookupDataSet + KeyFields + LookupKeyFields.
    assert any(
        fk["columns"] == ["cliente_id"]
        and fk["ref_table"] == "clientes"
        and fk["ref_columns"] == ["id"]
        for fk in pedidos["foreign_keys"]
    )

    # Query de unit .pas standalone foi capturada.
    assert any(
        q["kind"] == "insert" and "auditoria_liberacoes" in q["tables"]
        for q in catalog["embedded_queries"]
    )


def test_target_schema_sql_handles_cyclic_fks_and_materialized_view() -> None:
    """Resolve ciclos de FK movendo aresta de retorno para ALTER TABLE e emite MATERIALIZED VIEW."""
    cyclic_model: dict[str, Any] = {
        "version": 1,
        "project": "cyclic-demo",
        "sql_dialect": "postgresql",
        "tables": [
            {
                "name": "departments",
                "bounded_context": "org",
                "columns": [
                    {"name": "id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "manager_id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": True},
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {
                        "name": "fk_departments_manager",
                        "columns": ["manager_id"],
                        "ref_table": "employees",
                        "ref_columns": ["id"],
                        "on_delete": "SET NULL",
                    }
                ],
            },
            {
                "name": "employees",
                "bounded_context": "org",
                "columns": [
                    {"name": "id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                    {"name": "department_id", "logical_type": "integer", "sql_type": "INTEGER", "nullable": False},
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {
                        "name": "fk_employees_department",
                        "columns": ["department_id"],
                        "ref_table": "departments",
                        "ref_columns": ["id"],
                    }
                ],
            },
        ],
        "views_and_projections": [
            {
                "name": "mv_headcount",
                "kind": "materialized_view",
                "source_tables": ["departments", "employees"],
                "refresh_strategy": "REFRESH MATERIALIZED VIEW CONCURRENTLY",
                "sql_definition": "SELECT department_id, COUNT(*) AS total FROM employees GROUP BY department_id",
            }
        ],
        "column_lineage": [
            {
                "legacy_table": None,
                "legacy_column": None,
                "verdict": "NEW_FIELD",
                "target_table": "departments",
                "target_column": "id",
                "rationale": "Chave primária do departamento.",
            }
        ],
    }

    _assert_valid_against_schema(cyclic_model, "target-data-model.schema.json")
    ddl = generate_target_schema_sql(cyclic_model)
    assert "CREATE TABLE departments (" in ddl
    assert "CREATE TABLE employees (" in ddl
    assert "ALTER TABLE departments ADD CONSTRAINT fk_departments_manager FOREIGN KEY (manager_id) REFERENCES employees (id) ON DELETE SET NULL;" in ddl
    assert "CREATE MATERIALIZED VIEW mv_headcount AS" in ddl


def test_extract_static_data_catalog_sqlalchemy_django_typeorm_and_base_helper(
    tmp_path: Path,
) -> None:
    """Detecta modelos declarativos SQLAlchemy, Django e TypeORM e valida LegacyDataInventory."""
    from adapters.base import LegacyDataInventory, to_data_catalog_dict

    repo = tmp_path / "polyglot-orm"
    repo.mkdir()
    (repo / "sa_models.py").write_text(
        "class Invoice(Base):\n"
        "    __tablename__ = 'invoices'\n"
        "    id = Column(Integer, primary_key=True)\n"
        "    amount = Column(Numeric(12, 2), nullable=False)\n",
        encoding="utf-8",
    )
    (repo / "dj_models.py").write_text(
        "class CustomerNote(models.Model):\n"
        "    body = models.CharField(max_length=200)\n"
        "    class Meta:\n"
        "        db_table = 'customer_notes'\n",
        encoding="utf-8",
    )
    (repo / "product.entity.ts").write_text(
        "@Entity('products')\n"
        "export class Product {\n"
        "  @PrimaryGeneratedColumn()\n"
        "  id: number;\n"
        "  @Column({ type: 'varchar', length: 80 })\n"
        "  title: string;\n"
        "}\n",
        encoding="utf-8",
    )

    catalog = extract_static_data_catalog(repo, project="polyglot-orm")
    _assert_valid_against_schema(catalog, "data-catalog.schema.json")
    table_names = {t["name"] for t in catalog["tables"]}
    assert {"invoices", "customer_notes", "products"}.issubset(table_names)

    inv = LegacyDataInventory(
        project="polyglot-orm",
        source_adapter="default_atlas",
        sql_dialect=catalog["sql_dialect"],
        tables=catalog["tables"],
    )
    normalized = to_data_catalog_dict(inv)
    _assert_valid_against_schema(normalized, "data-catalog.schema.json")


def test_generate_target_schema_sql_neutralizes_ddl_injection_in_defaults_and_comments() -> None:
    """Garante neutralização de injeção SQL em DEFAULT e quebras de linha em comentários DDL."""
    malicious_model: dict[str, Any] = {
        "version": 1,
        "project": "foo\nDROP TABLE victims; --",
        "sql_dialect": "postgresql\r\nDROP TABLE victims;",
        "tables": [
            {
                "name": "victims",
                "bounded_context": "core\nDROP TABLE victims;",
                "description": "Tabela crítica\nDROP TABLE victims;\r\nDELETE FROM victims;",
                "columns": [
                    {
                        "name": "id",
                        "logical_type": "integer",
                        "sql_type": "INTEGER",
                        "nullable": False,
                    },
                    {
                        "name": "evil_quote",
                        "logical_type": "string",
                        "sql_type": "TEXT",
                        "nullable": False,
                        "default": "'x'; DROP TABLE users; --'",
                    },
                    {
                        "name": "evil_func",
                        "logical_type": "string",
                        "sql_type": "TEXT",
                        "nullable": False,
                        "default": "now(); DROP TABLE users; --()",
                    },
                    {
                        "name": "safe_quoted",
                        "logical_type": "string",
                        "sql_type": "TEXT",
                        "nullable": False,
                        "default": "'O''Reilly'",
                    },
                    {
                        "name": "created_at",
                        "logical_type": "timestamp",
                        "sql_type": "TIMESTAMP",
                        "nullable": False,
                        "default": "CURRENT_TIMESTAMP",
                    },
                ],
                "primary_key": ["id"],
            }
        ],
        "views_and_projections": [
            {
                "name": "v_victims",
                "kind": "view",
                "source_tables": ["victims"],
                "refresh_strategy": "immediate\nDROP TABLE victims;",
                "sql_definition": "SELECT id, evil_quote FROM victims",
            }
        ],
        "column_lineage": [],
    }

    ddl = generate_target_schema_sql(malicious_model)

    # Nenhuma linha executável pode começar com comandos injetados vindos de comentários.
    for raw_line in ddl.splitlines():
        stripped = raw_line.strip()
        assert not stripped.upper().startswith("DROP TABLE"), f"Quebra de comentário SQL detectada: {raw_line!r}"
        assert not stripped.upper().startswith("DELETE FROM"), f"Quebra de comentário SQL detectada: {raw_line!r}"

    # Defaults maliciosos devem ser escapados como literais string SQL seguros.
    assert "DEFAULT '''x''; DROP TABLE users; --'''" in ddl
    assert "DEFAULT 'now(); DROP TABLE users; --()'" in ddl
    # Defaults legítimos devem continuar funcionando sem alteração indevida.
    assert "DEFAULT 'O''Reilly'" in ddl
    assert "DEFAULT CURRENT_TIMESTAMP" in ddl

    # Execução real em SQLite confirma que nenhuma instrução maliciosa é executada.
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY);")
        conn.executescript(ddl.replace("CREATE OR REPLACE VIEW", "CREATE VIEW"))
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table';").fetchall()
        }
        assert {"users", "victims"}.issubset(tables)
    finally:
        conn.close()


def test_extract_static_data_catalog_rejects_binary_oversized_and_runs_linear_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rejeita arquivos binários (\\x00) e gigantes, e garante complexidade linear O(N) em ~200 KB."""
    repo_bin = tmp_path / "binary-repo"
    repo_bin.mkdir()
    (repo_bin / "corrupt.sql").write_bytes(
        b"CREATE TABLE fake_bin (id INT PRIMARY KEY);\x00\x01\x02BINARY_PAYLOAD"
    )
    (repo_bin / "corrupt.prisma").write_bytes(b"model Bin { id Int @id }\x00")

    catalog_bin = extract_static_data_catalog(repo_bin, project="binary-repo")
    assert catalog_bin["tables"] == []

    # Rejeição por tamanho acima de MAX_SOURCE_FILE_BYTES.
    repo_big = tmp_path / "oversized-repo"
    repo_big.mkdir()
    (repo_big / "too_large.sql").write_text(
        "CREATE TABLE oversized_tbl (id INT PRIMARY KEY);\n" + ("-- pad\n" * 40),
        encoding="utf-8",
    )
    monkeypatch.setattr(data_extractor, "MAX_SOURCE_FILE_BYTES", 128)
    catalog_big = extract_static_data_catalog(repo_big, project="oversized-repo")
    assert catalog_big["tables"] == []
    monkeypatch.undo()

    # Performance linear O(N) em script SQL de ~200 KB.
    repo_perf = tmp_path / "perf-repo"
    repo_perf.mkdir()
    stmt_template = (
        "CREATE TABLE tbl_{idx} (\n"
        "    id INTEGER PRIMARY KEY,\n"
        "    code VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',\n"
        "    amount NUMERIC(14, 2) NOT NULL DEFAULT 0.00\n"
        ");\n"
    )
    chunks = [stmt_template.format(idx=i) for i in range(1500)]
    big_sql = "".join(chunks)
    assert len(big_sql.encode("utf-8")) >= 200_000
    (repo_perf / "large_schema.sql").write_text(big_sql, encoding="utf-8")

    started = time.perf_counter()
    catalog_perf = extract_static_data_catalog(repo_perf, project="perf-repo")
    elapsed = time.perf_counter() - started

    assert len(catalog_perf["tables"]) == 1500
    assert elapsed < 0.5, f"Parsing de ~200 KB de SQL excedeu limite linear esperado: {elapsed:.3f}s"

