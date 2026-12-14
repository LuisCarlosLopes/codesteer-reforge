"""Testes unitários (com mocks) da ponte opcional scripts/impeccable_bridge.py."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import impeccable_bridge
from scripts.prototype_check import check_prototype
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR


def test_detect_impeccable_installation_checks_path_home_and_npx(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida ordem de detecção: PATH -> ~/.impeccable/bin -> npx --no-install (opt-in) -> ausente."""
    # 1. Ausente em tudo.
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    absent = impeccable_bridge.detect_impeccable_installation(home_dir=tmp_path, allow_npx=False)
    assert absent.available is False
    assert absent.mode == "unavailable"

    # 2. Encontrado em ~/.impeccable/bin/impeccable.
    bin_dir = tmp_path / ".impeccable" / "bin"
    bin_dir.mkdir(parents=True)
    home_bin = bin_dir / "impeccable"
    home_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    from_home = impeccable_bridge.detect_impeccable_installation(home_dir=tmp_path)
    assert from_home.available is True
    assert from_home.mode == "home_binary"
    assert from_home.command == (str(home_bin),)

    # 3. Prioridade para PATH quando disponível.
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/usr/local/bin/impeccable" if name == "impeccable" else None,
    )
    from_path = impeccable_bridge.detect_impeccable_installation(home_dir=tmp_path)
    assert from_path.available is True
    assert from_path.mode == "binary"
    assert from_path.command == ("/usr/local/bin/impeccable",)

    # 4. Fallback npx --no-install apenas quando allow_npx=True.
    home_bin.unlink()
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/usr/local/bin/npx" if name == "npx" else None,
    )
    without_npx = impeccable_bridge.detect_impeccable_installation(home_dir=tmp_path, allow_npx=False)
    assert without_npx.available is False

    with_npx = impeccable_bridge.detect_impeccable_installation(home_dir=tmp_path, allow_npx=True)
    assert with_npx.available is True
    assert with_npx.mode == "npx"
    assert with_npx.command == ("/usr/local/bin/npx", "--no-install", "impeccable")


def test_parse_impeccable_json_output_handles_multiple_schemas() -> None:
    """Normaliza achados de diferentes formatos JSON e mapeia severidades corretamente."""
    payload_list = json.dumps(
        [
            {"rule": "low-contrast", "severity": "P0", "message": "Contraste baixo", "line": 42},
            {"ruleId": "overused-font", "level": "warning", "description": "Fonte Inter detectada"},
        ]
    )
    findings_a = impeccable_bridge.parse_impeccable_json_output(payload_list)
    assert len(findings_a) == 2
    assert findings_a[0].rule_id == "low-contrast"
    assert findings_a[0].severity == "error"
    assert findings_a[0].line == 42
    assert findings_a[1].rule_id == "overused-font"
    assert findings_a[1].severity == "warning"

    payload_files = json.dumps(
        {
            "files": [
                {
                    "path": "prototype/index.html",
                    "findings": [
                        {
                            "id": "cramped-padding",
                            "severity": "medium",
                            "detail": "Padding estreito em botão",
                            "selector": "button.primary",
                        }
                    ],
                }
            ]
        }
    )
    findings_b = impeccable_bridge.parse_impeccable_json_output(payload_files)
    assert len(findings_b) == 1
    assert findings_b[0].rule_id == "cramped-padding"
    assert findings_b[0].severity == "warning"
    assert findings_b[0].element == "button.primary"


def test_run_impeccable_detect_handles_clean_findings_timeout_and_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida exit codes 0, 2, 1, timeout, JSON malformado e fallback quando ausente."""
    html_file = tmp_path / "index.html"
    html_file.write_text("<html><body>ok</body></html>", encoding="utf-8")

    # Ausente -> degrada graciosamente.
    monkeypatch.setattr(
        impeccable_bridge,
        "detect_impeccable_installation",
        lambda **_kwargs: impeccable_bridge.ImpeccableInstallation(
            available=False, mode="unavailable", detail="não instalado"
        ),
    )
    missing_report = impeccable_bridge.run_impeccable_detect(html_file)
    assert missing_report.available is False
    assert missing_report.executed is False

    # Disponível a partir daqui.
    monkeypatch.setattr(
        impeccable_bridge,
        "detect_impeccable_installation",
        lambda **_kwargs: impeccable_bridge.ImpeccableInstallation(
            available=True,
            mode="binary",
            executable="/usr/local/bin/impeccable",
            command=("/usr/local/bin/impeccable",),
        ),
    )

    # Exit 0 (limpo).
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="[]", stderr=""),
    )
    clean_report = impeccable_bridge.run_impeccable_detect(html_file)
    assert clean_report.available is True
    assert clean_report.executed is True
    assert clean_report.exit_code == 0
    assert clean_report.findings == []
    assert clean_report.error is None

    # Exit 2 (achados encontrados).
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=2,
            stdout=json.dumps(
                {
                    "findings": [
                        {"rule": "low-contrast", "severity": "error", "message": "Contraste 2.1:1"}
                    ]
                }
            ),
            stderr="",
        ),
    )
    findings_report = impeccable_bridge.run_impeccable_detect(html_file)
    assert findings_report.exit_code == 2
    assert len(findings_report.findings) == 1
    assert findings_report.findings[0].severity == "error"

    # Exit 1 (erro de execução).
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr="scan failed"),
    )
    err_report = impeccable_bridge.run_impeccable_detect(html_file)
    assert err_report.exit_code == 1
    assert err_report.error is not None and "scan failed" in err_report.error

    # Timeout.
    def _raise_timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["impeccable"], timeout=5)

    monkeypatch.setattr(subprocess, "run", _raise_timeout)
    timeout_report = impeccable_bridge.run_impeccable_detect(html_file, timeout=5)
    assert timeout_report.executed is False
    assert timeout_report.error is not None and "Tempo limite" in timeout_report.error


def test_prototype_check_with_impeccable_merges_findings_and_degrades_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Integração `check_prototype(..., with_impeccable=True)` mescla erros e não quebra quando ausente."""
    # 1. Ausente -> warning informativo, protótipo de referência continua PASS.
    monkeypatch.setattr(
        "scripts.prototype_check.run_impeccable_detect",
        lambda target, **_kwargs: impeccable_bridge.ImpeccableDetectReport(
            available=False,
            executed=False,
            target=str(target),
            error="Impeccable não instalado.",
        ),
    )
    fallback_report = check_prototype(EXAMPLE_ORDER_RELEASE_DIR, with_impeccable=True)
    assert fallback_report.passed is True
    assert any(w.code == "IMPECCABLE_UNAVAILABLE" for w in fallback_report.warnings)

    # 2. Disponível com achado severo -> bloqueia prototype_check com source="impeccable".
    monkeypatch.setattr(
        "scripts.prototype_check.run_impeccable_detect",
        lambda target, **_kwargs: impeccable_bridge.ImpeccableDetectReport(
            available=True,
            executed=True,
            target=str(target),
            mode="binary",
            exit_code=2,
            findings=[
                impeccable_bridge.ImpeccableFinding(
                    rule_id="hover-layout-shift",
                    severity="error",
                    message="Hover altera altura do botão causando layout shift.",
                    line=120,
                )
            ],
        ),
    )
    flagged_report = check_prototype(EXAMPLE_ORDER_RELEASE_DIR, with_impeccable=True)
    assert flagged_report.passed is False
    assert any(
        e.code == "IMPECCABLE_HOVER_LAYOUT_SHIFT" and e.source == "impeccable"
        for e in flagged_report.errors
    )
