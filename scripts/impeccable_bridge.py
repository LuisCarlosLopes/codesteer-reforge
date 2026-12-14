"""Ponte opcional e read-only para o detector determinístico do pbakaus/impeccable.

Segue a ADR-009: o Impeccable é uma ferramenta complementar 100% opcional (nunca obrigatória),
invocada exclusivamente sobre o protótipo isolado em .reforge/prototype/index.html, sem
nunca modificar o repositório legado nem efetuar downloads automáticos.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Permite execução direta via `python scripts/impeccable_bridge.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import resolve_user_path

DEFAULT_DETECT_TIMEOUT_SECONDS: int = 30
_ERROR_SEVERITIES: frozenset[str] = frozenset(
    {"error", "critical", "high", "blocker", "block", "p0", "p1"}
)


@dataclass(frozen=True)
class ImpeccableInstallation:
    """Descreve a disponibilidade local do executável/CLI do Impeccable."""

    available: bool
    mode: str  # "binary", "home_binary", "npx" ou "unavailable"
    executable: str | None = None
    command: tuple[str, ...] = ()
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serializa o estado da detecção local para dicionário JSON."""
        return {
            "available": self.available,
            "mode": self.mode,
            "executable": self.executable,
            "command": list(self.command),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ImpeccableFinding:
    """Achado normalizado emitido pelo detector determinístico do Impeccable."""

    rule_id: str
    severity: str  # "error" ou "warning"
    message: str
    line: int | None = None
    element: str | None = None
    raw_severity: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o achado normalizado para dicionário JSON."""
        data: dict[str, Any] = {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "source": "impeccable",
        }
        if self.line is not None:
            data["line"] = self.line
        if self.element is not None:
            data["element"] = self.element
        if self.raw_severity is not None:
            data["raw_severity"] = self.raw_severity
        return data


@dataclass
class ImpeccableDetectReport:
    """Resultado consolidado da execução opcional de `impeccable detect --json`."""

    available: bool
    executed: bool
    target: str
    mode: str = "unavailable"
    exit_code: int | None = None
    command: list[str] = field(default_factory=list)
    findings: list[ImpeccableFinding] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório da ponte Impeccable para dicionário JSON."""
        return {
            "available": self.available,
            "executed": self.executed,
            "target": self.target,
            "mode": self.mode,
            "exit_code": self.exit_code,
            "command": list(self.command),
            "findings_count": len(self.findings),
            "findings": [item.to_dict() for item in self.findings],
            "error": self.error,
        }


def detect_impeccable_installation(
    *,
    home_dir: Path | None = None,
    allow_npx: bool = False,
) -> ImpeccableInstallation:
    """Detecta instalação local do Impeccable sem executar downloads nem modificar arquivos."""
    path_binary = shutil.which("impeccable")
    if path_binary:
        return ImpeccableInstallation(
            available=True,
            mode="binary",
            executable=path_binary,
            command=(path_binary,),
            detail=f"Binário encontrado no PATH: {path_binary}",
        )

    resolved_home = resolve_user_path(home_dir) if home_dir is not None else Path.home()
    home_bin_dir = resolved_home / ".impeccable" / "bin"
    candidate_names = ("impeccable.exe", "impeccable") if os.name == "nt" else ("impeccable", "impeccable.exe")
    for candidate_name in candidate_names:
        candidate = home_bin_dir / candidate_name
        if candidate.is_file():
            resolved_str = str(candidate)
            return ImpeccableInstallation(
                available=True,
                mode="home_binary",
                executable=resolved_str,
                command=(resolved_str,),
                detail=f"Engine encontrado em ~/.impeccable/bin: {resolved_str}",
            )

    if allow_npx:
        npx_binary = shutil.which("npx")
        if npx_binary:
            return ImpeccableInstallation(
                available=True,
                mode="npx",
                executable=npx_binary,
                command=(npx_binary, "--no-install", "impeccable"),
                detail=f"Fallback npx --no-install disponível via {npx_binary} (sem download implícito).",
            )

    return ImpeccableInstallation(
        available=False,
        mode="unavailable",
        executable=None,
        command=(),
        detail=(
            "Impeccable não detectado no PATH nem em ~/.impeccable/bin. "
            "Opcional: o Reforge executa normalmente com prototype_check.py nativo."
        ),
    )


def _normalize_severity(raw: Any) -> tuple[str, str | None]:
    """Mapeia severidades diversas do Impeccable para 'error' ou 'warning'."""
    if raw is None:
        return "warning", None
    raw_str = str(raw).strip()
    if not raw_str:
        return "warning", None
    normalized = raw_str.lower()
    if normalized in _ERROR_SEVERITIES:
        return "error", raw_str
    return "warning", raw_str


def _extract_finding_dicts(payload: Any) -> list[dict[str, Any]]:
    """Extrai a lista de dicionários de achados aceitando variações conhecidas do JSON."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]

    if not isinstance(payload, dict):
        return []

    for list_key in ("findings", "results", "issues", "violations"):
        candidate = payload.get(list_key)
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]

    files_entries = payload.get("files")
    if isinstance(files_entries, list):
        collected: list[dict[str, Any]] = []
        for entry in files_entries:
            if not isinstance(entry, dict):
                continue
            for nested_key in ("findings", "issues", "results", "violations"):
                nested = entry.get(nested_key)
                if isinstance(nested, list):
                    collected.extend(item for item in nested if isinstance(item, dict))
        return collected

    return []


def parse_impeccable_json_output(raw_stdout: str) -> list[ImpeccableFinding]:
    """Faz parse defensivo da saída JSON de `impeccable detect --json`."""
    cleaned = raw_stdout.strip()
    if not cleaned:
        return []

    parsed = json.loads(cleaned)
    raw_items = _extract_finding_dicts(parsed)
    findings: list[ImpeccableFinding] = []

    for item in raw_items:
        rule_id = str(
            item.get("rule")
            or item.get("rule_id")
            or item.get("ruleId")
            or item.get("id")
            or "impeccable-finding"
        ).strip()
        message = str(
            item.get("message")
            or item.get("description")
            or item.get("detail")
            or item.get("title")
            or rule_id
        ).strip()
        severity, raw_severity = _normalize_severity(item.get("severity") or item.get("level"))

        raw_line = item.get("line")
        line_num: int | None = None
        if isinstance(raw_line, int) and not isinstance(raw_line, bool):
            line_num = raw_line
        elif isinstance(raw_line, str) and raw_line.isdigit():
            line_num = int(raw_line)

        raw_element = item.get("selector") or item.get("element")
        element = str(raw_element).strip() if raw_element is not None and str(raw_element).strip() else None

        findings.append(
            ImpeccableFinding(
                rule_id=rule_id,
                severity=severity,
                message=message,
                line=line_num,
                element=element,
                raw_severity=raw_severity,
            )
        )

    return findings


def run_impeccable_detect(
    target_html: Path,
    *,
    timeout: int = DEFAULT_DETECT_TIMEOUT_SECONDS,
    allow_npx: bool = False,
    home_dir: Path | None = None,
) -> ImpeccableDetectReport:
    """Executa `impeccable detect --json <target_html>` em modo read-only com fallback seguro."""
    resolved_target = resolve_user_path(target_html)
    if not resolved_target.is_file():
        return ImpeccableDetectReport(
            available=False,
            executed=False,
            target=str(resolved_target),
            error=f"Arquivo HTML alvo não encontrado para auditoria Impeccable: {resolved_target}",
        )

    installation = detect_impeccable_installation(home_dir=home_dir, allow_npx=allow_npx)
    if not installation.available or not installation.command:
        return ImpeccableDetectReport(
            available=False,
            executed=False,
            target=str(resolved_target),
            mode=installation.mode,
            error=installation.detail,
        )

    cmd = [*installation.command, "detect", "--json", str(resolved_target)]
    try:
        completed = subprocess.run(  # noqa: S603 — executável resolvido via PATH/~/.impeccable, shell=False
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ImpeccableDetectReport(
            available=True,
            executed=False,
            target=str(resolved_target),
            mode=installation.mode,
            command=cmd,
            error=f"Tempo limite excedido ({timeout}s) ao executar detector Impeccable.",
        )
    except OSError as exc:
        return ImpeccableDetectReport(
            available=True,
            executed=False,
            target=str(resolved_target),
            mode=installation.mode,
            command=cmd,
            error=f"Falha ao executar detector Impeccable: {exc}",
        )

    # Contrato do Impeccable: exit 0 = limpo; exit 2 = achados encontrados; exit 1 = falha de scan.
    if completed.returncode in {0, 2}:
        try:
            findings = parse_impeccable_json_output(completed.stdout)
        except json.JSONDecodeError as exc:
            return ImpeccableDetectReport(
                available=True,
                executed=True,
                target=str(resolved_target),
                mode=installation.mode,
                exit_code=completed.returncode,
                command=cmd,
                error=f"Saída JSON inválida do detector Impeccable: {exc}",
            )
        return ImpeccableDetectReport(
            available=True,
            executed=True,
            target=str(resolved_target),
            mode=installation.mode,
            exit_code=completed.returncode,
            command=cmd,
            findings=findings,
            error=None,
        )

    stderr_summary = (completed.stderr or completed.stdout or "").strip()
    if len(stderr_summary) > 300:
        stderr_summary = stderr_summary[:300] + "..."
    return ImpeccableDetectReport(
        available=True,
        executed=True,
        target=str(resolved_target),
        mode=installation.mode,
        exit_code=completed.returncode,
        command=cmd,
        error=(
            f"Detector Impeccable encerrou com código {completed.returncode}"
            + (f": {stderr_summary}" if stderr_summary else ".")
        ),
    )
