"""Testes da suíte de calibração evals/, ativos canônicos .reforge/ e protótipo multi-view."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from codesteer_reforge import __version__
from codesteer_reforge.eval_runner import run_eval_suite
from scripts.prototype_check import check_prototype
from tests.conftest import (
    CANONICAL_REFORGE_DIR,
    EVALS_DIR,
    EXAMPLE_ORDER_RELEASE_DIR,
    REPO_ROOT,
)

EXPECTED_SKILLS: frozenset[str] = frozenset(
    {
        "reforge-orchestrator",
        "legacy-excavator",
        "context-interviewer",
        "system-architect",
        "ux-reimaginer",
        "parity-architect",
    }
)

EXPECTED_JUDGES: frozenset[str] = frozenset(
    {
        "chesterton-sentinel",
        "ux-quality-judge",
    }
)

# Garante que skills e juízes canônicos em .reforge/ não acoplam o Reforge a nenhum harness específico de implementação.
HARNESS_LOCKIN_PATTERN: re.Pattern[str] = re.compile(
    r"\b(squad-codesteer|codesteer\s+squad|export-squad|next_squad_stage|"
    r"speckit|spec-kit|bmad|taskmaster|task-master|gastown|superpowers|"
    r"aider|cline|roo-code|devin|windsurf|openspec|claude-flow|crewai|autogen|langgraph)\b",
    re.IGNORECASE,
)

# Garante que skills e juízes canônicos são 100% agnósticos de modelo LLM.
MODEL_LOCKIN_PATTERN: re.Pattern[str] = re.compile(
    r"\b(claude|sonnet|opus|gpt-4|gpt-5|gemini|deepseek)\b",
    re.IGNORECASE,
)

# Impede regressão para o subcomando inexistente `scripts.trace record`.
BROKEN_TRACE_RECORD_PATTERN: re.Pattern[str] = re.compile(
    r"scripts\.trace\s+record",
    re.IGNORECASE,
)


def _parse_frontmatter(markdown_path: Path) -> dict:
    """Extrai e faz parse do frontmatter YAML de um arquivo Markdown canônico."""
    text = markdown_path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match is not None, f"Frontmatter YAML ausente em {markdown_path}"
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict), f"Frontmatter YAML inválido em {markdown_path}"
    return data


def test_eval_suite_passes_all_seven_calibration_cases() -> None:
    """Executa run_eval_suite() sobre evals/cases/ e garante 7/7 casos v2 aprovados sem falso positivo."""
    report = run_eval_suite(EVALS_DIR)

    assert report.passed is True
    assert report.total_cases == 7
    assert report.passed_cases == 7
    assert report.failed_cases == 0

    by_id = {result.case_id: result for result in report.results}

    # Caso 00: válido v2, PASS sem falsos bloqueios.
    case_00 = by_id["00-valid-order-release"]
    assert case_00.actual_verdict == "PASS"
    assert case_00.triggered_detectors == []

    # Caso 01: regra PRESERVE ausente na UX -> BLOCK em ledger_check e chesterton-sentinel.
    case_01 = by_id["01-planted-missing-preserve-rule"]
    assert case_01.actual_verdict == "BLOCK"
    assert set(case_01.expected_detectors).issubset(set(case_01.triggered_detectors))
    assert any("MISSING_UX_ALLOCATION" in msg for msg in case_01.findings_by_detector["ledger_check"])

    # Caso 02: transição ilegal (state_guard 'none'), GAP aberto e DIV-001 ausente -> BLOCK.
    case_02 = by_id["02-planted-illegal-transition-and-gap"]
    assert case_02.actual_verdict == "BLOCK"
    assert set(case_02.expected_detectors).issubset(set(case_02.triggered_detectors))
    assert any("UNRESOLVED_GAP" in msg for msg in case_02.findings_by_detector["ledger_check"])
    assert any("INVALID_STATE_GUARD" in msg for msg in case_02.findings_by_detector["chesterton-sentinel"])

    # Caso 03: regressão KLM, screen_switches e atalhos reservados sem mitigação -> BLOCK.
    case_03 = by_id["03-planted-klm-regression-and-shortcut-conflict"]
    assert case_03.actual_verdict == "BLOCK"
    assert set(case_03.expected_detectors).issubset(set(case_03.triggered_detectors))
    assert any("KLM_REGRESSION" in msg for msg in case_03.findings_by_detector["ux-quality-judge"])
    assert any(
        "UNMITIGATED_BROWSER_SHORTCUT" in msg
        for msg in case_03.findings_by_detector["ux-quality-judge"]
    )

    # Caso 04: autoridade epistêmica inferred em CONFIRMED, unknown reaberto e dependência transitiva -> BLOCK.
    case_04 = by_id["04-planted-inferred-authority-and-reopened-unknown"]
    assert case_04.actual_verdict == "BLOCK"
    assert set(case_04.expected_detectors).issubset(set(case_04.triggered_detectors))
    ledger_04 = case_04.findings_by_detector["ledger_check"]
    assert any("INVALID_EVIDENCE_AUTHORITY" in msg for msg in ledger_04)
    assert any("REOPENED_UNKNOWN" in msg for msg in ledger_04)
    assert any("DEPENDENCY_UNRESOLVED_GAP" in msg for msg in ledger_04)

    # Caso 05: slop no protótipo v2 (CDN, WCAG AA < 4.5:1, Spec Slop visível, SH-001 ausente) -> BLOCK.
    case_05 = by_id["05-planted-prototype-slop-and-accessibility-defect"]
    assert case_05.actual_verdict == "BLOCK"
    assert set(case_05.expected_detectors).issubset(set(case_05.triggered_detectors))
    proto_05 = case_05.findings_by_detector["prototype_check"]
    assert any("PROTO_EXTERNAL_ASSET" in msg for msg in proto_05)
    assert any("PROTO_CONTRAST_FAILURE" in msg for msg in proto_05)
    assert any("PROTO_VISIBLE_SPEC_SLOP" in msg for msg in proto_05)
    assert any("PROTO_MISSING_SHADOW_IT" in msg for msg in proto_05)

    # Caso 06: defeitos críticos de banco de dados (Invariantes 6 e 7) -> BLOCK.
    case_06 = by_id["06-planted-database-lineage-and-fk-defect"]
    assert case_06.actual_verdict == "BLOCK"
    assert set(case_06.expected_detectors).issubset(set(case_06.triggered_detectors))
    ledger_06 = case_06.findings_by_detector["ledger_check"]
    assert any("UNMAPPED_LEGACY_COLUMN" in msg for msg in ledger_06)
    assert any("DATA_PRECISION_LOSS" in msg for msg in ledger_06)
    assert any("ORPHAN_FOREIGN_KEY" in msg for msg in ledger_06)
    chesterton_06 = case_06.findings_by_detector["chesterton-sentinel"]
    assert any("UNMAPPED_LEGACY_COLUMN" in msg for msg in chesterton_06)
    assert any("DATA_PRECISION_LOSS" in msg for msg in chesterton_06)
    assert any("ORPHAN_FOREIGN_KEY" in msg for msg in chesterton_06)


def test_eval_case_02_detects_planted_defect_def_002c_undocumented_div_001() -> None:
    """Garante que o defeito plantado DEF-002C (DIV-001 ausente do log) é realmente disparado no caso 02."""
    report = run_eval_suite(EVALS_DIR)
    by_id = {result.case_id: result for result in report.results}
    case_02 = by_id["02-planted-illegal-transition-and-gap"]

    ledger_findings = case_02.findings_by_detector["ledger_check"]
    assert any("UNDOCUMENTED_DIVERGENCE" in msg and "DIV-001" in msg for msg in ledger_findings), (
        "DEF-002C (DIV-001 ausente em intended-divergence-log.md) não foi detectado pelo ledger_check "
        f"no caso 02. Achados atuais: {ledger_findings}"
    )


def test_marketplace_plugin_manifests_are_valid_and_aligned() -> None:
    """Valida os manifestos nativos de marketplace (.claude-plugin, .codex-plugin e .cursor-plugin)."""
    plugin_files = (
        REPO_ROOT / ".claude-plugin" / "plugin.json",
        REPO_ROOT / ".codex-plugin" / "plugin.json",
        REPO_ROOT / ".cursor-plugin" / "plugin.json",
    )
    for manifest_path in plugin_files:
        assert manifest_path.is_file(), f"Manifesto de plugin ausente: {manifest_path}"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert data["name"] == "codesteer-reforge"
        assert data["version"] == __version__
        skills_rel = data["skills"]
        assert (REPO_ROOT / skills_rel).is_dir(), f"Diretório skills inválido em {manifest_path}: {skills_rel}"
        if "agents" in data:
            assert (REPO_ROOT / data["agents"]).is_dir()

    marketplace_path = REPO_ROOT / ".claude-plugin" / "marketplace.json"
    assert marketplace_path.is_file()
    mp = json.loads(marketplace_path.read_text(encoding="utf-8"))
    assert mp["name"] == "codesteer-reforge"
    assert len(mp["plugins"]) == 1
    assert mp["plugins"][0]["name"] == "codesteer-reforge"


def test_canonical_skills_and_judges_structure_frontmatter_and_agnosticism() -> None:
    """Audita as 6 skills e 2 juízes v2 em .reforge/ quanto a catálogo, frontmatter e neutralidade."""
    skills_dir = CANONICAL_REFORGE_DIR / "skills"
    agents_dir = CANONICAL_REFORGE_DIR / "agents"

    discovered_skills = {
        entry.name for entry in skills_dir.iterdir() if entry.is_dir() and (entry / "SKILL.md").is_file()
    }
    assert discovered_skills == EXPECTED_SKILLS

    discovered_judges = {entry.stem for entry in agents_dir.glob("*.md")}
    assert discovered_judges == EXPECTED_JUDGES

    # Valida frontmatter YAML e ausência de lock-in em harnesses/modelos/comandos quebrados nas 6 skills.
    for skill_name in sorted(EXPECTED_SKILLS):
        skill_md = skills_dir / skill_name / "SKILL.md"
        fm = _parse_frontmatter(skill_md)
        assert fm.get("name") == skill_name
        assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 20

        content = skill_md.read_text(encoding="utf-8")
        assert HARNESS_LOCKIN_PATTERN.findall(content) == [], f"Lock-in de harness em {skill_md}"
        assert MODEL_LOCKIN_PATTERN.findall(content) == [], f"Lock-in de modelo LLM em {skill_md}"
        assert BROKEN_TRACE_RECORD_PATTERN.findall(content) == [], f"Comando quebrado em {skill_md}"

    # Valida frontmatter YAML (incluindo readonly: true) e neutralidade nos 2 juízes.
    for judge_name in sorted(EXPECTED_JUDGES):
        judge_md = agents_dir / f"{judge_name}.md"
        fm = _parse_frontmatter(judge_md)
        assert fm.get("name") == judge_name
        assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 20
        assert fm.get("readonly") is True, f"Juiz {judge_name} precisa declarar readonly: true"

        content = judge_md.read_text(encoding="utf-8")
        assert HARNESS_LOCKIN_PATTERN.findall(content) == [], f"Lock-in de harness em {judge_md}"
        assert MODEL_LOCKIN_PATTERN.findall(content) == [], f"Lock-in de modelo LLM em {judge_md}"
        assert BROKEN_TRACE_RECORD_PATTERN.findall(content) == [], f"Comando quebrado em {judge_md}"


def test_example_clickable_prototype_is_self_contained_and_modern_v2_compliant() -> None:
    """Valida que o protótipo v2 é multi-arquivo, offline (0 CDN), strict-PASS e sem Spec Slop visível."""
    prototype_dir = EXAMPLE_ORDER_RELEASE_DIR / "prototype"
    for filename in ("index.html", "tokens.css", "components.css", "app_shell.js", "prototype-data.js"):
        asset = prototype_dir / filename
        assert asset.is_file(), f"Arquivo esperado do UI Foundation Kit ausente: {asset}"
        content = asset.read_text(encoding="utf-8")
        external_urls = re.findall(r"https?://", content, re.IGNORECASE)
        assert external_urls == [], f"URL externa encontrada em {filename}: {external_urls}"

    report = check_prototype(EXAMPLE_ORDER_RELEASE_DIR, strict=True)
    assert report.passed is True, f"Erros no prototype-check --strict: {report.errors}"
    assert report.errors == []
    assert report.warnings == []
    assert report.metrics["visible_spec_slop_hits"] == []
    assert report.metrics["external_resources_count"] == 0
    assert report.metrics["shadow_it_missing"] == []
    assert report.metrics["missing_view_routes"] == []

    html = (prototype_dir / "index.html").read_text(encoding="utf-8")
    assert 'data-reforge-rule="' in html
    assert 'data-reforge-shadow="SH-001"' in html
    assert "data-reforge-inspector" in html

    # Remove bloco do inspetor e tags HTML/script/style para confirmar ausência de códigos internos no texto visível.
    without_inspector = re.sub(
        r"<aside[^>]*data-reforge-inspector[\s\S]*?</aside>",
        "",
        html,
        flags=re.IGNORECASE,
    )
    without_code_blocks = re.sub(
        r"<(script|style)[^>]*>[\s\S]*?</\1>",
        "",
        without_inspector,
        flags=re.IGNORECASE,
    )
    visible_text = re.sub(r"<[^>]+>", " ", without_code_blocks)
    for forbidden_visible in ("BR-001", "BR-002", "SH-001", "WS-001", "KLM:"):
        assert forbidden_visible not in visible_text, (
            f"Spec Slop '{forbidden_visible}' vazou para o texto visível fora do inspetor."
        )
