"""Fixtures compartilhadas e helpers determinísticos da suíte de testes do CodeSteer Reforge."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
EXAMPLE_ORDER_RELEASE_DIR: Path = REPO_ROOT / "examples" / "order-release-reforge"
EVALS_DIR: Path = REPO_ROOT / "evals"
CANONICAL_REFORGE_DIR: Path = REPO_ROOT / "_reforge"
SCHEMAS_DIR: Path = REPO_ROOT / "schemas"


def compute_sha256(file_path: Path) -> str:
    """Calcula o hash SHA-256 hexadecimal de um arquivo de forma determinística."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_directory_hashes(
    root: Path,
    exclude: set[str] | None = None,
) -> dict[str, str]:
    """Tira um snapshot completo de hashes SHA-256 de todos os arquivos sob root.

    Permite provar matematicamente a imutabilidade do repositório legado (P3),
    excluindo apenas diretórios explicitamente permitidos (como `.reforge`).
    """
    excluded_names = exclude if exclude is not None else {".reforge"}
    resolved_root = root.resolve()
    hashes: dict[str, str] = {}

    for path in sorted(resolved_root.rglob("*"), key=lambda p: p.as_posix()):
        rel_parts = path.relative_to(resolved_root).parts
        if any(part in excluded_names for part in rel_parts):
            continue
        if path.is_file():
            rel_posix = path.relative_to(resolved_root).as_posix()
            hashes[rel_posix] = compute_sha256(path)

    return hashes


def read_yaml_file(path: Path) -> dict[str, Any]:
    """Lê um arquivo YAML como dicionário Python."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"Esperado objeto YAML em {path}"
    return data


def write_yaml_file(path: Path, data: dict[str, Any]) -> None:
    """Grava um dicionário Python em formato YAML UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def populate_synthetic_legacy_repo(repo_dir: Path) -> Path:
    """Popula um mini repositório legado moderno (6 telas TSX + SQL estático) para testes."""
    screens_dir = repo_dir / "src" / "screens"
    orders_dir = repo_dir / "src" / "orders"
    sql_dir = repo_dir / "db" / "procedures"
    screens_dir.mkdir(parents=True, exist_ok=True)
    orders_dir.mkdir(parents=True, exist_ok=True)
    sql_dir.mkdir(parents=True, exist_ok=True)

    # 6 telas fragmentadas que simulam um módulo legado de liberação de pedidos B2B.
    screens: dict[str, str] = {
        "OrderQueueScreen.tsx": """
import React from "react";

export function OrderQueueScreen() {
  const handleSelect = () => fetch("/api/v1/orders");
  return (
    <section>
      <h1>Fila de Pedidos Pendentes</h1>
      <input name="search" onChange={handleSelect} />
      <button onClick={handleSelect}>Filtrar</button>
      <DataGrid />
    </section>
  );
}
""".strip(),
        "CustomerCreditScreen.tsx": """
import React from "react";

export function CustomerCreditScreen() {
  const query = "SELECT available_credit FROM customers WHERE id = $1";
  const handleRefresh = () => fetch("/api/v1/customers/credit");
  return (
    <div>
      <h1>Consulta de Limite de Credito</h1>
      <button onClick={handleRefresh}>Atualizar</button>
      <CreditSummary />
    </div>
  );
}
""".strip(),
        "OverdueInvoicesScreen.tsx": """
import React from "react";

export function OverdueInvoicesScreen() {
  const sql = "SELECT * FROM overdue_invoices JOIN customers ON customers.id = overdue_invoices.customer_id";
  const handleExport = () => fetch("/api/v1/finance/overdue");
  return (
    <div>
      <h1>Titulos Vencidos do Cliente</h1>
      <table><tbody><tr><td>Titulo</td></tr></tbody></table>
      <button onClick={handleExport}>Exportar</button>
    </div>
  );
}
""".strip(),
        "OrderItemsStockScreen.tsx": """
import React from "react";

export function OrderItemsStockScreen() {
  const sql = "SELECT sku, qty FROM order_items JOIN stock_balances ON stock_balances.sku = order_items.sku";
  const handleRecalc = () => fetch("/api/v1/orders/items");
  return (
    <form onSubmit={handleRecalc}>
      <h1>Itens e Estoque do Pedido</h1>
      <input name="discount" onBlur={handleRecalc} />
      <button type="submit">Recalcular</button>
    </form>
  );
}
""".strip(),
        "ReleaseApprovalModal.tsx": """
import React from "react";

export function ReleaseApprovalModal() {
  const sql = "UPDATE orders SET status = 'APPROVED' WHERE id = $1";
  const handleApprove = () => fetch("/api/v1/orders/approve");
  return (
    <dialog>
      <h2>Liberacao Gerencial do Pedido</h2>
      <textarea name="overrideReason" onChange={handleApprove} />
      <button onClick={handleApprove}>Liberar Pedido</button>
    </dialog>
  );
}
""".strip(),
        "ApprovalHistoryScreen.tsx": """
import React from "react";

export function ApprovalHistoryScreen() {
  const sql = "SELECT * FROM approval_audit_log WHERE order_id = $1";
  const handleLoad = () => fetch("/api/v1/orders/history");
  return (
    <div>
      <h1>Historico de Liberacoes</h1>
      <button onClick={handleLoad}>Consultar</button>
      <AuditTable />
    </div>
  );
}
""".strip(),
    }

    for filename, content in screens.items():
        (screens_dir / filename).write_text(content + "\n", encoding="utf-8")

    # Arquivo de teste unitário dentro de screens/ que NÃO deve entrar no inventário de telas.
    (screens_dir / "OrderQueueScreen.test.tsx").write_text(
        'test("renders", () => expect(true).toBe(true));\n',
        encoding="utf-8",
    )

    # Regra de domínio em TypeScript.
    (orders_dir / "approval.ts").write_text(
        """
export interface ApprovalContext {
  orderTotal: number;
  availableCredit: number;
  actorRole: "ANALYST" | "MANAGER";
}

export function canApproveOrder(ctx: ApprovalContext): boolean {
  if (ctx.orderTotal > ctx.availableCredit && ctx.actorRole !== "MANAGER") {
    return false;
  }
  return true;
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    # Stored procedure SQL estática.
    (sql_dir / "sp_check_overdue.sql").write_text(
        """
CREATE OR REPLACE FUNCTION sp_check_overdue(p_customer_id INT)
RETURNS BOOLEAN AS $$
BEGIN
  RETURN EXISTS (
    SELECT 1
    FROM overdue_invoices
    WHERE customer_id = p_customer_id
      AND overdue_days > 15
  );
END;
$$ LANGUAGE plpgsql;
""".strip()
        + "\n",
        encoding="utf-8",
    )

    return repo_dir


@pytest.fixture()
def repo_root() -> Path:
    """Retorna a raiz do repositório CodeSteer Reforge."""
    return REPO_ROOT


@pytest.fixture()
def isolated_order_release(tmp_path: Path) -> Path:
    """Cria uma cópia isolada de examples/order-release-reforge/ dentro de tmp_path."""
    dest = tmp_path / "order-release-reforge"
    shutil.copytree(EXAMPLE_ORDER_RELEASE_DIR, dest)
    return dest


@pytest.fixture()
def synthetic_legacy_repo(tmp_path: Path) -> Path:
    """Cria um mini repositório legado sintético com 6 telas TSX e SQL estático."""
    repo_dir = tmp_path / "legacy-b2b-erp"
    return populate_synthetic_legacy_repo(repo_dir)
