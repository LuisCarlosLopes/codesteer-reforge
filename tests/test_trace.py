"""Testes unitários e de bloqueio para a máquina de estados e auditoria em scripts/trace.py."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from scripts import trace
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, compute_sha256, read_yaml_file, write_yaml_file


def _read_trace_events(reforge_dir: Path) -> list[dict]:
    """Lê todos os eventos JSONL gravados em .reforge/trace.jsonl."""
    trace_file = reforge_dir / trace.TRACE_FILENAME
    assert trace_file.is_file()
    lines = [line for line in trace_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def _copy_example_artifacts_into(reforge_dir: Path) -> None:
    """Copia os artefatos válidos do exemplo de referência para um diretório .reforge."""
    for subdir in ("discovery", "reimagine", "prototype", "verification", "handoff"):
        src = EXAMPLE_ORDER_RELEASE_DIR / subdir
        dst = reforge_dir / subdir
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)


def test_initialize_state_and_append_trace_event_with_utc_and_sha256(tmp_path: Path) -> None:
    """Valida inicialização de state.json e gravação de eventos com timestamp UTC e SHA-256 real."""
    repo_dir = tmp_path / "legacy-app"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"

    state = trace.initialize_state(
        reforge_dir=reforge_dir,
        project="legacy-app",
        repo_path=repo_dir,
        adapter_name="default_atlas",
        atlas_indexed=True,
    )

    assert state["version"] == 1
    assert state["project"] == "legacy-app"
    assert state["current_phase"] == "init"
    assert state["atlas_indexed"] is True
    assert state["gates"]["gate_1"]["approved"] is False
    assert state["gates"]["gate_2"]["approved"] is False
    assert state["gates"]["gate_3"]["approved"] is False

    # Valida timestamp UTC parseável em formato ISO-8601 com offset explícito.
    created_dt = datetime.fromisoformat(state["created_at"])
    assert created_dt.tzinfo is not None

    # Cria artefato real e registra evento com artefato existente e artefato ausente.
    sample_artifact = reforge_dir / "discovery" / "surface.json"
    sample_artifact.parent.mkdir(parents=True, exist_ok=True)
    sample_artifact.write_text('{"modules": ["orders"]}\n', encoding="utf-8")
    missing_artifact = reforge_dir / "discovery" / "missing.yaml"

    event = trace.append_trace_event(
        reforge_dir=reforge_dir,
        event_type="discovery_snapshot",
        phase="discovery",
        actor="cartographer",
        details={"modules_count": 1},
        artifacts=[sample_artifact, missing_artifact],
    )

    event_dt = datetime.fromisoformat(event["timestamp"])
    assert event_dt.tzinfo is not None
    assert event["artifacts"][0]["path"] == "discovery/surface.json"
    assert event["artifacts"][0]["exists"] is True
    assert event["artifacts"][0]["sha256"] == compute_sha256(sample_artifact)
    assert event["artifacts"][1]["exists"] is False
    assert event["artifacts"][1]["sha256"] is None

    events = _read_trace_events(reforge_dir)
    assert len(events) == 2
    assert events[0]["event_type"] == "session_initialized"
    assert events[1]["event_type"] == "discovery_snapshot"


def test_full_happy_path_phases_and_gates(tmp_path: Path) -> None:
    """Valida o fluxo feliz completo de fases (init -> completed) e aprovação dos 3 Gates HITL."""
    repo_dir = tmp_path / "legacy-erp"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"

    trace.initialize_state(
        reforge_dir=reforge_dir,
        project="legacy-erp",
        repo_path=repo_dir,
        adapter_name="default_atlas",
        atlas_indexed=False,
    )

    # Avança para discovery e popula artefatos completos do exemplo.
    state = trace.advance_phase(reforge_dir, "discovery")
    assert state["current_phase"] == "discovery"

    _copy_example_artifacts_into(reforge_dir)

    # Gate 1 -> reimagine -> verification -> Gate 2 -> handoff -> Gate 3 -> completed.
    state = trace.record_gate_approval(
        reforge_dir,
        gate="gate_1",
        approved_by="maria.silva",
        notes="Regras e Shadow IT validados",
    )
    assert state["gates"]["gate_1"]["approved"] is True
    assert state["gates"]["gate_1"]["status"] == "approved"

    state = trace.advance_phase(reforge_dir, "reimagine")
    assert state["current_phase"] == "reimagine"

    state = trace.advance_phase(reforge_dir, "verification")
    assert state["current_phase"] == "verification"

    state = trace.record_gate_approval(
        reforge_dir,
        gate="gate_2",
        approved_by="joao.souza",
        notes="Prototipo e juizes aprovados",
    )
    assert state["gates"]["gate_2"]["approved"] is True

    state = trace.advance_phase(reforge_dir, "handoff")
    assert state["current_phase"] == "handoff"

    state = trace.record_gate_approval(
        reforge_dir,
        gate="gate_3",
        approved_by="qa.lead",
        notes="Outcome parity comprovada",
        slice_id="001-order-release",
    )
    assert state["gates"]["gate_3"]["approved"] is True
    assert state["gates"]["gate_3"]["slices"]["001-order-release"]["approved"] is True

    state = trace.advance_phase(reforge_dir, "completed")
    assert state["current_phase"] == "completed"
    assert [entry["phase"] for entry in state["phase_history"]] == [
        "init",
        "discovery",
        "reimagine",
        "verification",
        "handoff",
        "completed",
    ]


def test_advance_to_reimagine_blocks_without_gate_1(tmp_path: Path) -> None:
    """Impede avanço para reimagine sem aprovação prévia do Gate 1 e sem rule-ledger.yaml."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)

    violations = trace.validate_phase_preconditions(reforge_dir, "reimagine")
    assert any("Gate 1" in v for v in violations)
    assert any("discovery/rule-ledger.yaml" in v for v in violations)

    with pytest.raises(ValueError, match="Gate 1"):
        trace.advance_phase(reforge_dir, "reimagine")


def test_gate_2_blocks_when_required_artifacts_missing(tmp_path: Path) -> None:
    """Impede aprovação do Gate 2 quando faltam artefatos obrigatórios de reimagine/verification."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)

    with pytest.raises(ValueError, match="Gate 2 exige o artefato obrigatório"):
        trace.record_gate_approval(reforge_dir, gate="gate_2", approved_by="reviewer")


def test_gate_2_blocks_when_ledger_check_fails(tmp_path: Path) -> None:
    """Impede aprovação do Gate 2 quando ledger_check acusa erro de fechamento."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)
    _copy_example_artifacts_into(reforge_dir)

    # Remove uma regra de rule-decisions.yaml para quebrar a Invariante 1 no ledger_check.
    decisions_path = reforge_dir / "reimagine" / "rule-decisions.yaml"
    decisions = read_yaml_file(decisions_path)
    decisions["decisions"] = [d for d in decisions["decisions"] if d["rule_id"] != "BR-001"]
    write_yaml_file(decisions_path, decisions)

    with pytest.raises(ValueError, match="UNDECIDED_RULE"):
        trace.record_gate_approval(reforge_dir, gate="gate_2", approved_by="reviewer")


def test_gate_2_blocks_when_chesterton_judgement_has_explicit_block(tmp_path: Path) -> None:
    """Impede aprovação do Gate 2 quando chesterton-judgement.md emite veredito BLOCK."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)
    _copy_example_artifacts_into(reforge_dir)

    judge_path = reforge_dir / "verification" / "chesterton-judgement.md"
    judge_path.write_text("# Chesterton\n\n- **Veredito:** `BLOCK`\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Veredito BLOCK detectado"):
        trace.record_gate_approval(reforge_dir, gate="gate_2", approved_by="reviewer")


def test_gate_2_blocks_canonical_veredito_final_block_template(tmp_path: Path) -> None:
    """Impede aprovação do Gate 2 usando o template oficial `- **Veredito Final:** `BLOCK`` dos juízes.

    Audita conformidade exata com o template obrigatório em `.reforge/agents/chesterton-sentinel.md`
    e `.reforge/agents/ux-ergonomics-judge.md`.
    """
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)
    _copy_example_artifacts_into(reforge_dir)

    judge_path = reforge_dir / "verification" / "chesterton-judgement.md"
    original_text = judge_path.read_text(encoding="utf-8")
    # Substitui apenas o veredito final do exemplo oficial de PASS para BLOCK.
    blocked_text = original_text.replace("- **Veredito Final:** `PASS`", "- **Veredito Final:** `BLOCK`")
    assert "- **Veredito Final:** `BLOCK`" in blocked_text
    judge_path.write_text(blocked_text, encoding="utf-8")

    with pytest.raises(ValueError, match="Veredito BLOCK detectado"):
        trace.record_gate_approval(reforge_dir, gate="gate_2", approved_by="reviewer")


def test_advance_to_handoff_blocks_without_gate_2(tmp_path: Path) -> None:
    """Impede avanço para handoff quando Gate 2 não está aprovado."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)
    _copy_example_artifacts_into(reforge_dir)

    with pytest.raises(ValueError, match="Gate 2"):
        trace.advance_phase(reforge_dir, "handoff")


def test_gate_3_blocks_without_slice_id_or_without_gate_2(tmp_path: Path) -> None:
    """Impede aprovação do Gate 3 sem slice_id ou sem Gate 2 aprovado previamente."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)
    _copy_example_artifacts_into(reforge_dir)

    with pytest.raises(ValueError, match="slice_id"):
        trace.record_gate_approval(reforge_dir, gate="gate_3", approved_by="qa.lead")

    with pytest.raises(ValueError, match="Gate 2"):
        trace.record_gate_approval(
            reforge_dir,
            gate="gate_3",
            approved_by="qa.lead",
            slice_id="001-order-release",
        )


def test_advance_to_completed_blocks_without_approved_slice_in_gate_3(tmp_path: Path) -> None:
    """Impede avanço para completed quando nenhuma fatia foi aprovada no Gate 3."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"
    trace.initialize_state(reforge_dir, "repo", repo_dir, "default_atlas", False)
    _copy_example_artifacts_into(reforge_dir)

    trace.record_gate_approval(reforge_dir, gate="gate_2", approved_by="reviewer")

    with pytest.raises(ValueError, match="Gate 3"):
        trace.advance_phase(reforge_dir, "completed")

    # Mesmo uma rejeição de fatia no Gate 3 não libera completed.
    trace.record_gate_approval(
        reforge_dir,
        gate="gate_3",
        approved_by="qa.lead",
        approved=False,
        slice_id="001-order-release",
        notes="Falhou cenário de margem",
    )
    with pytest.raises(ValueError, match="Gate 3"):
        trace.advance_phase(reforge_dir, "completed")


def test_trace_standalone_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Valida todos os subcomandos da CLI standalone scripts/trace.py."""
    repo_dir = tmp_path / "cli-repo"
    repo_dir.mkdir()
    reforge_dir = repo_dir / ".reforge"

    # init
    rc = trace.main(
        [
            "init",
            "--reforge-dir",
            str(reforge_dir),
            "--project",
            "cli-repo",
            "--repo",
            str(repo_dir),
            "--adapter",
            "default_atlas",
            "--atlas-indexed",
        ]
    )
    assert rc == 0
    init_out = json.loads(capsys.readouterr().out)
    assert init_out["current_phase"] == "init"
    assert init_out["atlas_indexed"] is True

    # event
    rc = trace.main(
        [
            "event",
            "--reforge-dir",
            str(reforge_dir),
            "--type",
            "custom_audit",
            "--phase",
            "init",
            "--actor",
            "qa-bot",
            "--details-json",
            '{"ok": true}',
        ]
    )
    assert rc == 0
    event_out = json.loads(capsys.readouterr().out)
    assert event_out["event_type"] == "custom_audit"
    assert event_out["details"] == {"ok": True}

    # advance bloqueado sem Gate 1 deve retornar código 1.
    rc = trace.main(["advance", "--reforge-dir", str(reforge_dir), "--phase", "reimagine"])
    assert rc == 1
    assert "Erro:" in capsys.readouterr().err

    # Popula discovery/rule-ledger.yaml, aprova Gate 1, avança para reimagine e consulta status.
    _copy_example_artifacts_into(reforge_dir)
    rc = trace.main(
        [
            "gate",
            "--reforge-dir",
            str(reforge_dir),
            "--gate",
            "gate_1",
            "--approved-by",
            "cli-human",
            "--notes",
            "OK via CLI",
        ]
    )
    assert rc == 0
    capsys.readouterr()

    rc = trace.main(["advance", "--reforge-dir", str(reforge_dir), "--phase", "reimagine"])
    assert rc == 0
    capsys.readouterr()

    rc = trace.main(["status", "--reforge-dir", str(reforge_dir)])
    assert rc == 0
    status_out = json.loads(capsys.readouterr().out)
    assert status_out["current_phase"] == "reimagine"
    assert status_out["gates"]["gate_1"]["approved"] is True
